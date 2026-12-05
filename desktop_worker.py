"""Isolated engine worker; all FFmpeg descendants terminate with this process."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import desktop_core as core
import lab

JOB_HANDLE = None


def contain_children():
    global JOB_HANDLE
    if os.name != "nt":
        os.setsid()
        return
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BasicLimits),
                    ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    handle = kernel.CreateJobObjectW(None, None)
    limits = ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x2000
    if not handle or not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess()):
        raise ctypes.WinError(ctypes.get_last_error())
    JOB_HANDLE = handle


def event(**value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def progress_ff(total):
    original = lab.ff

    def invoke(args, capture=False):
        if capture:
            return original(args, capture=True)
        dest = Path(str(args[-1])).name
        final = dest == "final.mp4"
        event(status="Сборка видео" if final else "Обработка: " + dest, progress=0 if final else -1)
        command = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-filter_complex_threads", "2",
                   "-progress", "pipe:1", "-nostats", *map(str, args)]
        with tempfile.TemporaryFile() as errors:
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors,
                                  text=True, encoding="utf-8", errors="replace") as child:
                for line in child.stdout:
                    if final and total and line.startswith("out_time_us="):
                        try:
                            event(progress=min(99, int(int(line.split("=")[1]) / 1_000_000 / total * 100)))
                        except ValueError:
                            pass
                code = child.wait()
            if code:
                errors.seek(max(0, errors.seek(0, 2) - 5000))
                raise RuntimeError(errors.read().decode("utf-8", "replace"))
        return None

    return invoke


def main(action, argument):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    contain_children()
    argument = Path(argument)
    event(status="Подготовка", progress=-1)
    if action == "inspect":
        request = core.read_json(argument, {})
        rows = []
        for path in core.collect_paths(request["paths"]):
            try:
                info = lab.probe(path)
                rows.append({"path": str(path), "info": info})
            except (ValueError, OSError, subprocess.CalledProcessError):
                rows.append({"path": str(path), "error": "FFprobe не смог прочитать файл"})
        event(rows=rows)
    elif action == "import":
        request = core.read_json(argument, {})
        count = core.import_sources(request["project"], request["assignments"])
        event(status=f"Скопировано файлов: {count}")
    elif action == "export":
        request = core.read_json(argument, {})
        event(status="Результаты: " + str(core.export_results(request["project"], request["root"])))
    elif action in ("wb-preview", "wb-render"):
        import wb_cards as wb

        request = core.read_json(argument, {})
        card = wb.Card(Path(request["project"]))
        lab.ff = progress_ff(None)
        if action == "wb-preview":
            wb.preview(card)
            event(stamp=wb.checked_stamp(card))
        else:
            wb.approve(card, request["stamp"])
            wb.render(card)
    elif action in ("update-check", "update-download"):
        import desktop_updates as updates
        if action == "update-check":
            event(update=updates.check())
        else:
            request = core.read_json(argument, {})
            path = updates.download(request, lambda value: event(progress=value, status="Загрузка обновления"))
            event(installer=str(path))
    elif action in ("init", "init-short", "demo"):
        lab.ff = progress_ff(None)
        lab.init(argument, demo=action == "demo", short=action == "init-short", layers=action == "init")
    elif action in ("analyze", "preview", "render"):
        project, cfg, files = lab.load(argument)
        lab.ff = progress_ff(cfg["duration"])
        event(status="Локальный анализ", progress=-1)
        info = lab.analyze(project, cfg, files)
        if cfg["profile"] == "short":
            seconds = lab.short_duration(cfg, info)
            event(status=f"Длительность ролика: {seconds:.2f} с")
            lab.ff = progress_ff(seconds)
        if action in ("preview", "render") and lab.automatic_masks(cfg, files):
            event(status="Автоматическое выделение корпуса, пламени и свечения…", progress=-1)
        elif action in ("preview", "render") and cfg["profile"] == "short" and cfg["dna_pulse"]:
            event(status="Анализ баса и подготовка спирали…", progress=-1)
        if action == "preview":
            lab.preview(project, cfg, files, info)
        elif action == "render":
            lab.approve(project, cfg, files)
            lab.render(project, cfg, files, info)
    else:
        raise ValueError("Неизвестная операция.")
    event(progress=100, status="Готово")
