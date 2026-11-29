"""Read-only GitHub Release client; authenticity is independent of GitHub."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

import desktop_core as core

REPO = "flaunti/Magic_Svet_Lab"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
REPOSITORY = f"https://api.github.com/repos/{REPO}"
MANIFEST = "MagicSvetLab-update.json"
SIGNATURE = "MagicSvetLab-update.sig"
MAX_INSTALLER = 2_000_000_000


def version(value):
    match = re.fullmatch(r"v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", value)
    if not match:
        raise ValueError("Нестабильная или неизвестная версия.")
    return tuple(map(int, match.groups()))


def installer_name(tag):
    return f"MagicSvetLab-{'.'.join(map(str, version(tag)))}-Setup.exe"


def safe_https(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.hostname not in {
        "api.github.com", "github.com", "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
    }:
        raise ValueError("Недоверенный адрес GitHub.")
    return url


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, safe_https(newurl))


def open_url(url):
    request = urllib.request.Request(safe_https(url), headers={"User-Agent": "MagicSvetLab/" + core.VERSION})
    return urllib.request.build_opener(GitHubRedirect()).open(request, timeout=20)


def read_url(url, maximum):
    with open_url(url) as response:
        data = response.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("Слишком большой ответ GitHub.")
    return data


def asset_url(release, name):
    tag = release["tag_name"]
    expected = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    matches = [asset for asset in release["assets"] if asset["name"] == name]
    if len(matches) != 1 or matches[0]["browser_download_url"] != expected:
        raise ValueError("Отсутствует ожидаемый файл релиза: " + name)
    return expected


def public_key():
    path = core.runtime_path() / "release_public_key.pem"
    if not path.is_file():
        raise ValueError("В этой сборке нет доверенного ключа выпуска; установка обновлений запрещена.")
    key = serialization.load_pem_public_key(path.read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Неверный ключ выпуска.")
    return key


def verify_manifest(raw, signature, tag, key=None):
    key = public_key() if key is None else key
    try:
        key.verify(base64.b64decode(signature.strip(), validate=True), raw)
    except InvalidSignature as exc:
        raise InvalidSignature("Подпись манифеста обновления не прошла проверку.") from exc
    manifest = json.loads(raw)
    if (manifest.get("repository") != REPO or manifest.get("version") != tag
            or manifest.get("installer") != installer_name(tag)
            or not re.fullmatch("[0-9a-f]{64}", manifest.get("sha256", ""))
            or type(manifest.get("size")) is not int or not 0 < manifest["size"] <= MAX_INSTALLER):
        raise ValueError("Подписанный манифест не соответствует релизу.")
    return manifest


def check(current=core.VERSION):
    try:
        release = json.loads(read_url(LATEST, 1_000_000))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            try:
                repository = json.loads(read_url(REPOSITORY, 200_000))
                if repository.get("full_name") == REPO and repository.get("private") is False:
                    return None
            except (urllib.error.URLError, ValueError, OSError):
                pass
            raise RuntimeError("Не удалось получить сведения об обновлениях. Репозиторий недоступен.") from None
        raise RuntimeError("GitHub временно не отвечает. Попробуйте проверить обновления позже.") from None
    except (urllib.error.URLError, TimeoutError):
        raise RuntimeError("Нет связи с GitHub. Работать в приложении можно как обычно.") from None
    tag = release["tag_name"]
    if release.get("draft") or release.get("prerelease") or version(tag) <= version(current):
        return None
    raw = read_url(asset_url(release, MANIFEST), 65536)
    sig = read_url(asset_url(release, SIGNATURE), 1024)
    manifest = verify_manifest(raw, sig, tag)
    return {"tag": tag, "notes": str(release.get("body") or "")[:50000],
            "raw": raw.decode(), "signature": sig.decode(), "manifest": manifest,
            "url": asset_url(release, manifest["installer"])}


def validate_package(info):
    tag = info["tag"]
    manifest = verify_manifest(info["raw"].encode(), info["signature"].encode(), tag)
    if version(tag) <= version(core.VERSION):
        raise ValueError("Установка старой версии через обновление запрещена.")
    expected = f"https://github.com/{REPO}/releases/download/{tag}/{manifest['installer']}"
    if info["url"] != expected:
        raise ValueError("Адрес установщика не соответствует подписи.")
    return manifest


def verify_file(path, manifest):
    hasher = hashlib.sha256()
    size = 0
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
            size += len(chunk)
    if size != manifest["size"] or hasher.hexdigest() != manifest["sha256"]:
        raise ValueError("Размер или SHA-256 установщика не совпадает.")


def download(info, status=lambda value: None):
    manifest = validate_package(info)
    directory = core.data_dir() / "updates"
    directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=directory, suffix=".part")
    path = Path(name)
    try:
        with os.fdopen(fd, "wb") as target, open_url(info["url"]) as response:
            total = 0
            for chunk in iter(lambda: response.read(1024 * 1024), b""):
                total += len(chunk)
                if total > manifest["size"]:
                    raise ValueError("Установщик больше подписанного размера.")
                target.write(chunk)
                status(int(total * 100 / manifest["size"]))
        verify_file(path, manifest)
        dest = directory / manifest["installer"]
        os.replace(path, dest)
        return dest
    finally:
        path.unlink(missing_ok=True)


def verified_installer(info, path):
    manifest = validate_package(info)
    path = Path(path)
    if path.resolve() != (core.data_dir() / "updates" / manifest["installer"]).resolve():
        raise ValueError("Неожиданный путь установщика.")
    verify_file(path, manifest)
    return path
