"""Bass envelope and a centered, independent spiral layer for short projects."""
from __future__ import annotations

import math
import os
import subprocess
from contextlib import contextmanager

import cv2
import numpy as np
from PIL import Image, ImageOps

RATE = 8000
HOP = 80
FFT = 512
MAX_SCALE = 1.04
FF = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error"]


def bass_envelope(samples):
    import gateway
    os.environ.setdefault("NUMBA_CACHE_DIR", str(gateway.data_dir() / "numba-cache"))
    from librosa.core.convert import fft_frequencies
    from librosa.core.spectrum import stft

    if samples.size < FFT:
        return np.zeros(2, np.float32)
    frequency = fft_frequencies(sr=RATE, n_fft=FFT)
    band = (frequency >= 45) & (frequency <= 160)
    spectrum = stft(samples, n_fft=FFT, hop_length=HOP, window="hann")
    level = np.sqrt(np.mean(np.abs(spectrum[band]) ** 2, axis=0))
    baseline, crest = np.percentile(level, (25, 98))
    if crest < 0.015 or crest - baseline < crest * 0.09:
        return np.zeros_like(level)
    signal = np.clip((level - baseline) / (crest - baseline), 0, 1)
    smooth = np.empty_like(signal)
    prev = 0.0
    for i, current in enumerate(signal):
        response = 0.28 if current > prev else 0.065
        prev += (current - prev) * response
        smooth[i] = prev
    return smooth / max(float(smooth.max()), 0.000001)


def track_envelope(path):
    print("Анализ низких частот для пульсации…", flush=True)
    raw = subprocess.run([*FF, "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE),
                          "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1"],
                         check=True, stdout=subprocess.PIPE).stdout
    return bass_envelope(np.frombuffer(raw, "<f4"))


class Spiral:
    def __init__(self, path, media, output, fps, envelope):
        self.path = path
        self.media = media
        self.fps = fps
        self.envelope = envelope
        w, h = media["stream"]["width"], media["stream"]["height"]
        scale = min(output[0] * 0.60 / w, output[1] * 0.82 / h)
        self.width, self.height = max(2, round(w * scale)), max(2, round(h * scale))
        self.canvas = (math.ceil(self.width * MAX_SCALE) + 2, math.ceil(self.height * MAX_SCALE) + 2)
        self.image = None
        if media["duration"] is None:
            with Image.open(path) as source:
                photo = ImageOps.exif_transpose(source).convert("RGBA").resize((self.width, self.height), Image.Resampling.LANCZOS)
                self.image = np.asarray(photo).copy()
            if self.image[:, :, 3].min() == 255:
                bright = self.image[:, :, :3].max(axis=2).astype(np.float32)
                self.image[:, :, 3] = np.rint(np.clip((bright - 9) / 54, 0, 1) * 255).astype(np.uint8)

    def frame(self, raw, time):
        cycle = time * RATE / HOP
        if self.envelope is None:
            scale = 1.0
        else:
            length = max(1, len(self.envelope) - 1)
            index = cycle % length
            sample = np.interp(index, (math.floor(index), math.floor(index)+1), self.envelope[math.floor(index):math.floor(index)+2])
            scale = 1 + (MAX_SCALE - 1) * float(sample)
        w, h = round(self.width * scale), round(self.height * scale)
        sprite = cv2.resize(raw, (w, h), interpolation=cv2.INTER_LINEAR)
        frame = np.zeros((self.canvas[1], self.canvas[0], 4), np.uint8)
        x, y = (self.canvas[0] - w) // 2, (self.canvas[1] - h) // 2
        frame[y:y+h, x:x+w] = sprite
        return frame

    @contextmanager
    def frames(self, time=0, repeat=False):
        if self.image is not None:
            yield lambda: self.image
            return
        stream = self.media["stream"]
        decoder = []
        key = ""
        if stream.get("tags", {}).get("alpha_mode") == "1" and stream.get("codec_name") in ("vp8", "vp9"):
            decoder = ["-c:v", "libvpx-vp9" if stream["codec_name"] == "vp9" else "libvpx"]
        elif not stream.get("pix_fmt", "").startswith(("rgba", "argb", "bgra", "abgr", "yuva", "gbrap")):
            key = ",colorkey=0x000000:0.065:0.18"
        position = ["-ss", str(time % self.media["duration"])] if time else []
        loop = ["-stream_loop", "-1"] if repeat else []
        graph = f"fps={self.fps},scale={self.width}:{self.height}:flags=lanczos,format=rgba{key}"
        command = [*FF, *loop, *position, *decoder, "-i", str(self.path), "-an", "-vf", graph]
        if not repeat:
            command.extend(("-frames:v", "1"))
        command.extend(("-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1"))
        size = self.width * self.height * 4
        with subprocess.Popen(command, stdout=subprocess.PIPE) as reader:
            def read():
                raw = reader.stdout.read(size)
                if len(raw) != size:
                    raise ValueError("Не удалось прочитать кадр спирали.")
                return np.frombuffer(raw, np.uint8).reshape(self.height, self.width, 4)
            try:
                yield read
            finally:
                if reader.poll() is None:
                    reader.kill()

    def preview(self, target, time):
        with self.frames(time) as read:
            Image.fromarray(self.frame(read(), time)).save(target)

    def animation(self, target, duration):
        print("Подготовка слоя спирали…", flush=True)
        w, h = self.canvas
        command = [*FF, "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}",
                   "-framerate", str(self.fps), "-i", "pipe:0", "-c:v", "qtrle", "-pix_fmt", "argb", str(target)]
        with self.frames(repeat=True) as read, subprocess.Popen(command, stdin=subprocess.PIPE) as writer:
            try:
                for frame in range(round(duration * self.fps)):
                    writer.stdin.write(self.frame(read(), frame / self.fps).tobytes())
                writer.stdin.close()
                if writer.wait():
                    raise ValueError("Не удалось подготовить анимацию спирали.")
            finally:
                if writer.poll() is None:
                    writer.kill()
