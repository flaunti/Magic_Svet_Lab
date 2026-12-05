"""Local, bounded light integration and texture enhancement for WB pictures."""
import cv2
import numpy as np
from PIL import Image


def integrate(candle, site, spiral, overlap, reflection, sharpen):
    rgba = np.asarray(candle).copy()
    rgb = rgba[:, :, :3].astype(np.float32)
    alpha = rgba[:, :, 3].astype(np.float32) / 255
    sigma = max(5, candle.width / 17)
    ambient = cv2.GaussianBlur(np.asarray(site.convert("RGB"), dtype=np.float32), (0, 0), sigma)
    luminance = ambient @ np.array((0.2126, 0.7152, 0.0722), np.float32)
    gain = (0.90 + luminance / 255 * 0.22)[:, :, None]
    rgb *= gain
    distance = cv2.distanceTransform((alpha >= 0.50).astype(np.uint8), cv2.DIST_L2, 3)
    wrap = np.exp(-0.5 * (distance / max(1.7, candle.width * 0.015)) ** 2) * alpha * 0.30
    rgb = rgb * (1 - wrap[:, :, None]) + ambient * wrap[:, :, None]
    if reflection:
        sprite = np.asarray(spiral.convert("RGBA"), dtype=np.float32)
        weight = sprite[:, :, 3] * (sprite[:, :, :3].max(axis=2) / 255) ** 2
        light = (sprite[:, :, :3] * weight[:, :, None]).sum(axis=(0, 1)) / max(1, weight.sum())
        fade = np.maximum(0, 1 - np.arange(candle.height, dtype=np.float32) / max(1, overlap * 1.65))
        rgb += (255 - rgb) * ((light / 255)[None, None, :]) * fade[:, None, None] * reflection
    if sharpen:
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        # Restrict sharpening to original, sufficiently opaque texture.
        detail = np.clip(gray - cv2.GaussianBlur(gray, (0, 0), 1.1), -22, 22)
        rgb += detail[:, :, None] * sharpen * np.clip((alpha - 0.60) / 0.40, 0, 1)[:, :, None]
    rgba[:, :, :3] = np.rint(np.clip(rgb, 0, 255)).astype(np.uint8)
    return Image.fromarray(rgba)
