"""Local state and non-destructive project operations for Desktop Edition."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import gateway
import lab

VERSION = "0.4.5"
BUILD = "1"
UI_SCALES = (0, 85, 100, 115, 125, 150, 175, 200)
FFMPEG_DISTRIBUTION = "ffmpeg-9.0.2-essentials_build"
DEFAULT_SETTINGS = {
    "projects": str(Path.home() / "Documents" / "Magic Svet Lab" / "Projects"),
    "results": "",
    "endpoint": gateway.BASE,
    "model": gateway.TEST_MODEL,
    "check_updates": True,
    "ui_scale": 0,
}
SLOTS = {
    "candle": "Свеча", "candle_body": "Маска корпуса", "candle_flame": "Маска пламени",
    "candle_glow": "Маска свечения и дыма", "bg_1": "Фон · начало", "bg_2": "Фон · пик",
    "bg_3": "Фон · финал", "music_1": "Музыка · начало",
    "music_2": "Музыка · пик", "music_3": "Музыка · финал",
    "nature_1": "Природа · начало", "nature_2": "Природа · пик",
    "nature_3": "Природа · финал", "fire": "Огонь",
    "heartbeat": "Пульс", "logo_herb": "Герб PNG",
}
SHORT_SLOTS = {"bg_1": "Фон", "music_1": "Трек", "dna_spiral": "Спираль ДНК (необязательно)"}
EDITABLE = {
    "candle_width", "candle_x", "candle_y", "zoom", "peak", "glow",
    "blend", "nature_volume", "fire_volume", "heartbeat_volume", "heartbeat_auto",
}
EXPORT_FILES = ("final.mp4", "master.wav", "description.txt", "render_report.json")


def data_dir():
    return gateway.data_dir() / "desktop"


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".write-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default


def settings():
    value = read_json(data_dir() / "settings.json", {})
    if not isinstance(value, dict):
        raise ValueError("Неверный формат настроек.")
    result = DEFAULT_SETTINGS | value
    result["ui_scale"] = ui_scale(result["ui_scale"])
    return result


def save_settings(value):
    value = dict(value)
    value["endpoint"] = endpoint(value["endpoint"])
    if not value["model"].strip():
        raise ValueError("Укажите модель.")
    value["ui_scale"] = ui_scale(value.get("ui_scale"))
    atomic_json(data_dir() / "settings.json", value)


def ui_scale(value):
    return value if type(value) is int and value in UI_SCALES else 0


def effective_ui_scale(value, width, height):
    selected = ui_scale(value)
    if selected:
        return selected
    if width >= 3000 and height >= 1600:
        return 150
    if width >= 2300 and height >= 1250:
        return 125
    if width >= 1850 and height >= 950:
        return 115
    return 100


def endpoint(value):
    url = urlsplit(value.strip().rstrip("/"))
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.query or url.fragment or url.path not in ("", "/v1")):
        raise ValueError("Укажите HTTPS-адрес совместимого Messages API без параметров.")
    return "https://" + url.netloc.lower()


def credential_path(base):
    base = endpoint(base)
    if base == gateway.BASE:
        return gateway.key_path()
    return data_dir() / "keys" / (hashlib.sha256(base.encode()).hexdigest() + ".dpapi")


def save_key(base, key):
    path = credential_path(base)
    key = gateway.validate_key(key.strip())
    encrypted = gateway.dpapi(key.encode())
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encrypted)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def load_key(base):
    path = credential_path(base)
    if not path.is_file():
        raise ValueError("Введите ключ для выбранного API в настройках.")
    return gateway.validate_key(gateway.dpapi(path.read_bytes(), decrypt=True).decode())


def project_path(root, name):
    if (not name or name in (".", "..") or name.endswith((".", " "))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or name.split(".")[0].upper() in
            {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}):
        raise ValueError("Некорректное имя папки проекта.")
    return Path(root).resolve() / name


def is_project(path):
    return (Path(path) / "project.json").is_file() and (Path(path) / "input").is_dir()


def list_projects(root):
    root = Path(root)
    return sorted((p for p in root.iterdir() if p.is_dir() and is_project(p)),
                  key=lambda p: p.name.casefold()) if root.is_dir() else []


def history_path(project):
    identity = os.path.normcase(str(Path(project).resolve()))
    return data_dir() / "sessions" / (hashlib.sha256(identity.encode()).hexdigest() + ".json")


def sessions(project):
    return read_json(history_path(project), [])


def save_sessions(project, value):
    atomic_json(history_path(project), value)


def config(project):
    value = lab.DEFAULTS | read_json(Path(project) / "project.json", {})
    lab.validate_config(value)
    return value


def save_config(project, value):
    lab.validate_config(value)
    atomic_json(Path(project) / "project.json", value)


def preview_current(project):
    try:
        project, cfg, files = lab.load(Path(project))
        output = project / "output"
        stamp = read_json(output / "preview.json", {})
        return stamp.get("fingerprint") == lab.fingerprint(cfg, files) and all(
            (output / f"preview_{name}.jpg").is_file() for name in ("start", "peak", "end"))
    except (ValueError, OSError, KeyError, TypeError):
        return False


def project_stage(project):
    if not project:
        return "welcome"
    output = Path(project) / "output"
    if (output / "final.mp4").is_file():
        try:
            report = read_json(output / "render_report.json", {})
        except (ValueError, OSError):
            return "result"
        return "done" if report.get("audio_target_pass") is True else "result"
    try:
        lab.load(Path(project))
    except (ValueError, OSError, KeyError, TypeError):
        return "sources"
    if preview_current(project):
        return "render"
    return "preview" if (output / "analysis.json").is_file() else "analyze"


def is_demo_project(project):
    if not project:
        return False
    try:
        value = config(project)
        return value["profile"] == "protocol" and (value["duration"], value["width"], value["height"], value["fps"]) == (18, 640, 360, 24)
    except (ValueError, OSError, KeyError, TypeError):
        return False


def proposed_config(project, changes):
    if not isinstance(changes, dict) or not changes or not changes.keys() <= EDITABLE:
        raise ValueError("Предложены недопустимые параметры монтажа.")
    current = config(project)
    for key, value in changes.items():
        original = current[key]
        if isinstance(original, bool):
            valid = type(value) is bool
        elif isinstance(original, str):
            valid = isinstance(value, str) and len(value) <= 300
        else:
            valid = type(value) in (int, float)
        if not valid:
            raise ValueError("Недопустимый тип параметра: " + key)
    result = current | changes
    lab.validate_config(result)
    return result


def collect_paths(paths, limit=500):
    result = {}
    allowed = lab.VIDEO_EXT | lab.AUDIO_EXT | lab.IMAGE_EXT
    for raw in paths:
        root = Path(raw)
        candidates = root.rglob("*") if root.is_dir() else (root,)
        for path in candidates:
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in allowed:
                continue
            resolved = path.resolve()
            result[os.path.normcase(str(resolved))] = resolved
            if len(result) > limit:
                raise ValueError(f"Не более {limit} медиафайлов за раз.")
    return list(result.values())


def compatible(path, info, slot, profile="protocol"):
    streams = {stream.get("codec_type") for stream in info.get("streams", [])}
    suffix = Path(path).suffix.lower()
    if profile == "short":
        if slot in ("bg_1", "dna_spiral"):
            return suffix in lab.VIDEO_EXT | lab.IMAGE_EXT and "video" in streams
        return slot == "music_1" and suffix in lab.AUDIO_EXT and "audio" in streams
    if slot == "logo_herb":
        return suffix == ".png" and "video" in streams
    if slot in ("candle_body", "candle_glow"):
        return suffix in lab.VIDEO_EXT | {".png"} and "video" in streams
    if slot in ("candle", "candle_flame") or slot.startswith("bg_"):
        return suffix in lab.VIDEO_EXT and "video" in streams
    return suffix in lab.AUDIO_EXT and "audio" in streams


def suggest_slots(rows, profile="protocol"):
    slots = SHORT_SLOTS if profile == "short" else SLOTS
    used = set()
    result = []
    for row in rows:
        path, info = Path(row["path"]), row.get("info", {})
        stem = path.stem.lower()
        candidate = stem
        if stem not in SLOTS:
            normalized = re.sub(r"[^\w]+", "_", stem, flags=re.UNICODE)
            aliases = {"свеча": "candle", "герб": "logo_herb", "logo": "logo_herb",
                       "огонь": "fire", "пульс": "heartbeat"}
            candidate = aliases.get(normalized, normalized)
            for prefix, role in (("фон", "bg"), ("background", "bg"), ("музыка", "music"), ("природа", "nature")):
                match = re.fullmatch(prefix + r"_?([123])", normalized)
                if match:
                    candidate = role + "_" + match[1]
        slot = candidate if candidate in slots and candidate not in used and compatible(path, info, candidate, profile) else ""
        if slot:
            used.add(slot)
        result.append(slot)
    if profile == "short":
        for slot in ("bg_1", "music_1"):
            candidates = [i for i, row in enumerate(rows) if not result[i]
                          and compatible(row["path"], row.get("info", {}), slot, profile)]
            if slot not in used and len(candidates) == 1:
                result[candidates[0]] = slot
        return result
    for slot, predicate in (
        ("logo_herb", lambda path, info: path.suffix.lower() == ".png"),
        ("candle", lambda path, info: any(
            stream.get("codec_type") == "video" and type(stream.get("width")) is int
            and type(stream.get("height")) is int and stream["height"] > stream["width"]
            for stream in info.get("streams", []))),
    ):
        if slot in used:
            continue
        candidates = [index for index, row in enumerate(rows) if not result[index]
                      and compatible(row["path"], row.get("info", {}), slot)
                      and predicate(Path(row["path"]), row.get("info", {}))]
        if len(candidates) == 1:
            result[candidates[0]] = slot
            used.add(slot)
    return result


def import_sources(project, assignments):
    folder = Path(project) / "input"
    profile = config(project)["profile"]
    used, plan = set(), []
    for path, info, slot in assignments:
        path = Path(path)
        if (slot not in (SHORT_SLOTS if profile == 'short' else SLOTS) or slot in used or not compatible(path, info, slot, profile)
                or any(p.stem.lower() == slot for p in folder.iterdir())):
            raise ValueError("Конфликт или несовместимый исходник: " + slot)
        used.add(slot)
        plan.append((path, folder / (slot + path.suffix.lower())))
    created = []
    try:
        for source, dest in plan:
            with source.open("rb") as reader, dest.open("xb") as writer:
                created.append(dest)
                shutil.copyfileobj(reader, writer)
    except BaseException:
        for dest in created:
            dest.unlink(missing_ok=True)
        raise
    return len(created)


def metadata_summary(project):
    analysis = read_json(Path(project) / "output" / "analysis.json", {})
    result = {}
    for slot, value in analysis.items():
        if slot not in SLOTS or not isinstance(value, dict):
            continue
        stream = value.get("stream", {})
        summary = {}
        if value.get("duration") is None or type(value["duration"]) in (int, float):
            summary["duration"] = value.get("duration")
        for key in ("width", "height", "channels"):
            if type(stream.get(key)) is int:
                summary[key] = stream[key]
        for key, pattern in (("avg_frame_rate", r"\d+/\d+"), ("sample_rate", r"\d+"),
                             ("codec_name", r"[a-zA-Z0-9_]{1,40}")):
            if isinstance(stream.get(key), str) and re.fullmatch(pattern, stream[key]):
                summary[key] = stream[key]
        result[slot] = summary
    return result


def export_results(project, root):
    project, root = Path(project), Path(root)
    source = project / "output"
    if not read_json(source / "render_report.json", {}).get("audio_target_pass"):
        raise ValueError("Нет успешно проверенного рендера.")
    root.mkdir(parents=True, exist_ok=True)
    target = root / project.name
    if target.exists():
        raise FileExistsError("Папка результатов уже существует: " + str(target))
    stage = Path(tempfile.mkdtemp(prefix=".magic-export-", dir=root))
    try:
        for name in EXPORT_FILES:
            shutil.copy2(source / name, stage / name)
        if target.exists():
            raise FileExistsError(str(target))
        stage.rename(target)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return target


def runtime_path():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def bundled_ffmpeg_directory():
    root = runtime_path() / "ffmpeg"
    for candidate in (root, root / FFMPEG_DISTRIBUTION / "bin"):
        if all((candidate / name).is_file() for name in ("ffmpeg.exe", "ffprobe.exe")):
            return candidate
    return None


def engine_command(action, argument):
    prefix = [str(Path(sys.executable).with_name("MagicSvetLabWorker.exe"))] if getattr(sys, "frozen", False) else [
        sys.executable, str(Path(__file__).with_name("desktop.py"))]
    return prefix + ["--worker", action, str(argument)]
