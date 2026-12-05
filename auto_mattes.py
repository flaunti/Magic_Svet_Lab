"""Local, non-generative foreground and emission mattes for candle originals."""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from candle_layers import rate

MODEL = Path(__file__).resolve().parent / "assets" / "u2netp" / "u2netp.onnx"
MODEL_SHA256 = "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8"
REVISION = 2
ROLES = ("candle_body", "candle_flame", "candle_glow")
MEAN = np.array((0.485, 0.456, 0.406), np.float32)
STD = np.array((0.229, 0.224, 0.225), np.float32)


@lru_cache(maxsize=1)
def model():
    raw = MODEL.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MODEL_SHA256:
        raise ValueError("Файл модели U²-NetP повреждён. Переустановите приложение.")
    cv2.setNumThreads(3)
    return cv2.dnn.readNetFromONNX(raw)


def saliency(rgb):
    resized = cv2.resize(rgb, (320, 320), interpolation=cv2.INTER_AREA).astype(np.float32)
    tensor = ((resized / max(float(resized.max()), 1) - MEAN) / STD).transpose(2, 0, 1)
    net = model()
    net.setInput(tensor[None].copy())
    mask = net.forward(net.getUnconnectedOutLayersNames()[0])[0, 0]
    if not np.isfinite(mask).all() or float(mask.max()) - float(mask.min()) < 0.015:
        return np.zeros(rgb.shape[:2], np.float32)
    return cv2.resize(mask, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)


def solid_components(mask, keep_small=False):
    """Fill internal holes without treating dark RGB as background."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    if count <= 1:
        return mask.astype(np.uint8)
    sizes = stats[1:, cv2.CC_STAT_AREA]
    largest = int(np.argmax(sizes)) + 1
    body = (labels == largest).astype(np.uint8)
    if keep_small:
        reachable = cv2.dilate(body, np.ones((9, 9), np.uint8)) > 0
        nearby = np.unique(labels[reachable])
        keep = [i for i in nearby if i and stats[i, cv2.CC_STAT_AREA] >= max(2, sizes.max() * 0.001)]
        body = np.isin(labels, keep).astype(np.uint8)
    contours, _ = cv2.findContours(body, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(body, contours, -1, 1, cv2.FILLED)
    return body


def soft_edge(solid, radius):
    return cv2.GaussianBlur(solid.astype(np.float32), (0, 0), radius)


def photo_alpha(rgb):
    """Blend a high resolution original edge with a local segmentation prior."""
    height, width = rgb.shape[:2]
    scale = min(1, 900 / max(height, width))
    work = cv2.resize(rgb, (max(2, round(width * scale)), max(2, round(height * scale))),
                      interpolation=cv2.INTER_AREA) if scale < 1 else rgb
    prior = saliency(work)
    selected = solid_components(prior >= 0.48, keep_small=True)
    fraction = float(selected.mean())
    if not 0.008 <= fraction <= 0.98:
        raise ValueError("Не удалось надёжно отделить свечу от фона. Выберите более контрастное фото целой свечи.")
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    outside = cv2.dilate(selected, kernel)
    inside = cv2.erode(selected, kernel)
    labels = np.where(outside, cv2.GC_PR_BGD, cv2.GC_BGD).astype(np.uint8)
    labels[selected > 0] = cv2.GC_PR_FGD
    labels[inside > 0] = cv2.GC_FGD
    if inside.any() and (labels == cv2.GC_BGD).any():
        cv2.grabCut(work, labels, None, np.zeros((1, 65), np.float64),
                    np.zeros((1, 65), np.float64), 1, cv2.GC_INIT_WITH_MASK)
        refined = solid_components((labels == cv2.GC_FGD) | (labels == cv2.GC_PR_FGD), keep_small=True)
    else:
        refined = selected
    alpha = np.rint(soft_edge(refined, 0.7) * 255).astype(np.uint8)
    return cv2.resize(alpha, (width, height), interpolation=cv2.INTER_LINEAR) if scale < 1 else alpha


def hot_pixels(rgb):
    red, green, blue = rgb.astype(np.float32).transpose(2, 0, 1)
    yellow = np.maximum(0, red - blue)
    colored = np.clip((red - 90) / 135, 0, 1) * np.clip(yellow / 40, 0, 1) * np.clip((green - 22) / 55, 0, 1)
    white = np.clip((np.minimum(np.minimum(red, green), blue) - 158) / 75, 0, 1)
    return np.maximum(colored, white)


def stable_body(samples):
    """Model prior and black-background support sampled across a locked shot."""
    rgb = np.median(samples, axis=0).astype(np.uint8)
    prior = np.median([saliency(frame) for frame in samples], axis=0)
    height, width = prior.shape
    border = np.concatenate((rgb[:, :max(1, width//15)].reshape(-1, 3), rgb[:, -max(1, width//15):].reshape(-1, 3)))
    level = float(np.percentile(border.max(axis=1), 70))
    visible = rgb.max(axis=2) > max(10, level + 9)
    changes = np.max(samples, axis=0).astype(np.int16) - np.min(samples, axis=0)
    hot = np.maximum.reduce([hot_pixels(frame) for frame in samples])
    spark = (hot > 0.38) & ((changes.max(axis=2) > 22) | (np.max(samples, axis=(0, 3)) >= 228))
    support = (prior > 0.55) | (visible & ((level < 25) | (prior > 0.24)))
    # Bright wax inside an opaque outline remains intact. Only hot protrusions in
    # the upper part of the subject are candidates for the separately timed flame.
    ys, _ = np.where(support)
    if ys.size:
        top = int(ys.min())
        bottom = int(ys.max())
        limit = top + round((bottom - top) * 0.56)
        support[:limit] &= ~cv2.dilate(spark.astype(np.uint8), np.ones((7, 7), np.uint8))[:limit].astype(bool)
    support = cv2.morphologyEx(support.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    body = solid_components(support, keep_small=True)
    if not 0.003 < float(body.mean()) < 0.9:
        raise ValueError("Не удалось выделить корпус свечи. Выберите устойчивый кадр со свечой на тёмном фоне.")
    # Stable texture can track modest camera movement without tracking the flame.
    core = cv2.erode(body, np.ones((7, 7), np.uint8))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    points = cv2.goodFeaturesToTrack(gray, 40, 0.02, 5, mask=core)
    return soft_edge(body, 0.75), gray, points


class VideoMatte:
    def __init__(self, samples):
        self.body, self.reference, self.points = stable_body(samples)
        self.offset = np.zeros(2, np.float32)

    def frame(self, rgb):
        body = self.body
        if self.points is not None and len(self.points) >= 5:
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            points, status, _ = cv2.calcOpticalFlowPyrLK(self.reference, gray, self.points, None,
                                                      winSize=(15, 15), maxLevel=2)
            if points is not None:
                valid = status.ravel().astype(bool)
                if valid.sum() >= 5:
                    shift = np.median((points - self.points)[valid, 0], axis=0)
                    if np.linalg.norm(shift) <= min(body.shape) * 0.15:
                        self.offset = 0.72 * self.offset + 0.28 * shift
            matrix = np.float32([[1, 0, self.offset[0]], [0, 1, self.offset[1]]])
            body = cv2.warpAffine(body, matrix, (body.shape[1], body.shape[0]))
        outside = 1 - np.clip(body * 1.45, 0, 1)
        fire = soft_edge(hot_pixels(rgb) * outside, 0.7)
        fire = np.clip(fire * 1.3, 0, 1) * outside
        luma = rgb.max(axis=2).astype(np.float32)
        glow = np.clip((luma - 5) / 52, 0, 0.85) * outside * (1 - 0.6 * fire)
        return np.rint(np.vstack((body, fire, glow)) * 255).astype(np.uint8).tobytes()


def video_mattes(source, media, root):
    """Generate bounded-memory, frame-aligned lossless mask videos once per source."""
    stream = media["stream"]
    frame_rate = rate(stream)
    width, height = stream["width"], stream["height"]
    scale = min(1, 720 / max(width, height))
    w, h = max(2, round(width * scale)), max(2, round(height * scale))
    stat = source.stat()
    key = hashlib.sha256(json.dumps([REVISION, MODEL_SHA256, str(source), stat.st_size,
                                     stat.st_mtime_ns, width, height, str(frame_rate)]).encode()).hexdigest()[:24]
    root.mkdir(parents=True, exist_ok=True)
    target = root / key
    outputs = {role: target / (role + ".mkv") for role in ROLES}
    if all(path.is_file() for path in outputs.values()):
        return outputs
    ffmpeg = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error"]
    size = w * h * 3
    transform = f"scale={w}:{h}:flags=area"
    print("Автоматическое выделение свечи и пламени…", flush=True)
    samples = []
    for part in (0.02, 0.19, 0.38, 0.57, 0.76, 0.94):
        frame = subprocess.run([*ffmpeg, "-ss", str(media["duration"] * part), "-i", str(source),
                                "-vf", transform, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                               check=True, stdout=subprocess.PIPE).stdout
        if len(frame) == size:
            samples.append(np.frombuffer(frame, np.uint8).reshape(h, w, 3))
    if not samples:
        raise ValueError("Не удалось прочитать кадры исходника свечи.")
    matte = VideoMatte(np.stack(samples))
    with tempfile.TemporaryDirectory(dir=root) as temporary:
        output = Path(temporary) / "mattes"
        output.mkdir()
        graph = "[0:v]split=3[a][b][c];" + ";".join(
            f"[{letter}]crop={w}:{h}:0:{i*h},format=gray[m{i}]"
            for i, letter in enumerate("abc"))
        args = [*ffmpeg, "-filter_complex_threads", "2", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h*3}",
                "-framerate", str(frame_rate), "-i", "pipe:0", "-filter_complex", graph]
        for i, role in enumerate(ROLES):
            args.extend(("-map", f"[m{i}]", "-c:v", "ffv1", "-threads", "2", str(output / (role+".mkv"))))
        decode = [*ffmpeg, "-i", str(source), "-vf", f"fps={frame_rate},{transform}",
                  "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        with subprocess.Popen(decode, stdout=subprocess.PIPE) as reader, subprocess.Popen(args, stdin=subprocess.PIPE) as writer:
            count = 0
            try:
                while True:
                    raw = reader.stdout.read(size)
                    if not raw:
                        break
                    if len(raw) != size:
                        raise ValueError("Декодирование исходника свечи прервалось.")
                    writer.stdin.write(matte.frame(np.frombuffer(raw, np.uint8).reshape(h, w, 3)))
                    count += 1
                writer.stdin.close()
                if reader.wait() or writer.wait() or not count:
                    raise ValueError("Не удалось создать видео масок.")
            finally:
                for child in (reader, writer):
                    if child.poll() is None:
                        child.kill()
        after = source.stat()
        if (after.st_size, after.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
            raise ValueError("Исходник свечи изменился во время подготовки масок.")
        try:
            output.rename(target)
        except OSError:
            if not all(path.is_file() for path in outputs.values()):
                raise
    return outputs
