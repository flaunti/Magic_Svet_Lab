"""Local photo cards and video covers assembled from the seller's real assets."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

import lab


SIZE = (1080, 1440)
FPS = 30
REVISION = 2
PREVIEWS = ("card-preview.jpg", "cover-start.jpg", "cover-middle.jpg", "cover-end.jpg")
RESAMPLE = Image.Resampling.LANCZOS
RUNES_FONT = Path(__file__).resolve().parent / "assets" / "noto-runic" / "NotoSansRunic-Regular.ttf"


class Card:
    def __init__(self, project):
        self.project = project.resolve()
        self.spec = self.project / "card.json"
        spec = self.spec.read_bytes()
        self.spec_hash = hashlib.sha256(spec).hexdigest()
        self.config = json.loads(spec.decode("utf-8-sig"))
        if not isinstance(self.config, dict):
            raise ValueError("card.json должен содержать объект с настройками.")
        self.title = self.label("title")
        self.formula = self.label("formula")
        self.candle = self.asset("candle")
        self.mask = self.asset("candle_mask", optional=True)
        self.background = self.asset("background")
        self.logo = self.asset("logo")
        self.spiral = self.asset("spiral")
        self.video = self.asset("spiral_video")
        self.video_mask = self.asset("spiral_video_mask", optional=True)
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        self.fallback_font = fonts / "georgia.ttf"
        self.title_font = self.font("title_font", self.fallback_font)
        self.formula_font = self.font("formula_font", self.title_font)
        self.overlap = self.number("overlap", 0.18, 0.15, 0.20)
        self.body_width = self.number("body_width", 0.30, 0.1, 0.6)
        self.root_width = self.number("spiral_root_width", 0.65, 0.15, 1)
        self.shadow_offset = self.number("shadow_offset", 0.025, -0.15, 0.15)
        self.reflection = self.number("reflection", 0.10, 0, 0.25)
        self.text_color = ImageColor.getcolor(self.label("text_color", "#e4c38d"), "RGBA")
        self.letter_spacing = self.number("letter_spacing", 0, -2, 22)
        self.shadow_blur = self.number("text_shadow_blur", 4, 0, 18)
        self.shadow_color = ImageColor.getcolor(self.label("text_shadow_color", "#00000090"), "RGBA")
        backdrop = self.config.get("text_backdrop_color")
        self.backdrop = ImageColor.getcolor(self.label("text_backdrop_color"), "RGBA") if backdrop is not None else None
        self.sharpen = self.number("sharpen", 0.28, 0, 0.8)
        self.output = self.project / "output"
        if self.output.is_symlink() or any(path.is_relative_to(self.output.resolve()) for path in self.assets()):
            raise ValueError("Папка output предназначена для сборки. Храните исходники в другой папке.")

    def asset(self, key, *, optional=False, default=None):
        value = self.config.get(key, default)
        if optional and value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Укажите файл «{key}» в card.json.")
        path = (self.project / value).resolve()
        if optional and not path.is_file():
            return None
        if not path.is_file():
            raise ValueError(f"Файл «{key}» не найден: {path}")
        return path

    def font(self, key, default):
        value = self.label(key, str(default))
        for root in (self.project, self.project / "Assets" / "Fonts", Path(__file__).parent / "Assets" / "Fonts"):
            path = (root / value).resolve()
            if path.is_file() and path.suffix.lower() in (".ttf", ".otf", ".ttc"):
                return path
        raise ValueError(f"Шрифт «{value}» не найден. Добавьте TTF, OTF или TTC в Assets/Fonts.")

    def label(self, key, default=None):
        value = self.config.get(key, default)
        if not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n"):
            raise ValueError(f"Укажите «{key}» одной строкой в card.json.")
        return value.strip()

    def number(self, key, default, low, high):
        value = self.config.get(key, default)
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"«{key}» должно быть в диапазоне {low}–{high}.")
        return value

    def assets(self):
        assets = [self.spec, self.candle, self.mask, self.background, self.logo, self.spiral,
                  self.video, self.video_mask, self.title_font, self.formula_font, self.fallback_font, RUNES_FONT]
        return [path for path in assets if path is not None]

    def fingerprint(self):
        hashes = [sha256(path) for path in self.assets()]
        if hashes[0] != self.spec_hash:
            raise ValueError("Настройки card.json изменились во время операции. Запустите команду снова.")
        return [REVISION, hashes]


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_image(path, mode):
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert(mode)


def transparent_image(path):
    image = read_image(path, "RGBA")
    if image.getchannel("A").getextrema()[0] == 255 or not image.getbbox(alpha_only=True):
        raise ValueError(f"Нужен непустой слой с прозрачностью: {path.name}")
    return image


def automatic_cutout(image):
    if image.getchannel("A").getextrema() == (255, 255):
        from auto_mattes import photo_alpha
        import numpy as np
        image.putalpha(Image.fromarray(photo_alpha(np.asarray(image.convert("RGB")))))
    if not image.getbbox(alpha_only=True):
        raise ValueError("Фото свечи полностью прозрачное.")
    return image


def candle_layer(card):
    image = read_image(card.candle, "RGBA")
    if card.mask is None:
        return automatic_cutout(image)
    mask = read_image(card.mask, "L")
    if mask.size != image.size or mask.getextrema() != (0, 255):
        raise ValueError("Маска свечи должна совпадать с фото по размеру и содержать прозрачный фон и непрозрачный корпус.")
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    return image


def make_mask(project):
    cfg = json.loads((project / "card.json").read_text(encoding="utf-8-sig"))
    source = (project / cfg["candle"]).resolve()
    target = project / "candle-mask.png"
    if target.exists():
        raise ValueError("candle-mask.png уже существует. Сохраните правки перед повторной сегментацией.")
    mask = automatic_cutout(read_image(source, "RGBA")).getchannel("A")
    with tempfile.TemporaryDirectory(dir=project) as temp:
        candidate = Path(temp) / target.name
        mask.save(candidate, "PNG")
        # A concurrent mask edit takes precedence over a fresh inference.
        os.link(candidate, target)
    print(f"Маска: {target}. Проверьте контур и укажите candle_mask в card.json.")


def styled_text(canvas, card, text, primary, y, max_size):
    fonts = tuple(dict.fromkeys((primary, card.fallback_font, RUNES_FONT)))
    for size in range(max_size, 23, -2):
        loaded = [ImageFont.truetype(str(path), size) for path in fonts]
        missing = [bytes(font.getmask("\U0010ffff")) for font in loaded]
        glyphs = []
        cursor = 0.0
        for char in text:
            font = next((font for font, empty in zip(loaded, missing)
                         if char.isspace() or bytes(font.getmask(char)) != empty), None)
            if font is None:
                raise ValueError(f"Для символа «{char}» нужен шрифт с этой буквой.")
            glyphs.append((char, font, cursor))
            cursor += font.getlength(char) + card.letter_spacing
        text_width = cursor - card.letter_spacing
        if text_width <= SIZE[0] * 0.87:
            break
    else:
        raise ValueError("Надпись слишком длинная для карточки.")
    left = (SIZE[0] - text_width) / 2
    baseline = y + size * 0.36
    layer = Image.new("RGBA", canvas.size)
    draw = ImageDraw.Draw(layer)
    if card.backdrop:
        draw.rounded_rectangle((left - 22, y - size * 0.66, left + text_width + 22, y + size * 0.66),
                               radius=14, fill=card.backdrop)
    canvas.alpha_composite(layer)
    if card.shadow_color[3]:
        shadow = Image.new("RGBA", canvas.size)
        draw = ImageDraw.Draw(shadow)
        for char, font, x in glyphs:
            draw.text((left + x + 1, baseline + 2), char, font=font, fill=card.shadow_color, anchor="ls")
        canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(card.shadow_blur)))
    draw = ImageDraw.Draw(canvas)
    for char, font, x in glyphs:
        draw.text((left + x, baseline), char, font=font, fill=card.text_color, anchor="ls")


def spiral_image(path):
    image = read_image(path, "RGBA")
    if image.getchannel("A").getextrema() == (255, 255):
        rgb = image.convert("RGB")
        red, green, blue = rgb.split()
        bright = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        image.putalpha(bright.point(lambda v: max(0, min(255, round((v - 9) * 255 / 54)))))
    if not image.getbbox(alpha_only=True):
        raise ValueError("Слой спирали пуст.")
    return image


def scene(card):
    """Return the background, original candle and titles, plus registered spiral geometry."""
    w, h = SIZE
    candle = candle_layer(card)
    bounds = candle.getbbox(alpha_only=True)
    if not bounds:
        raise ValueError("Маска скрыла всю свечу.")
    candle = ImageOps.contain(candle.crop(bounds), (round(w * card.body_width), round(h * 0.42)), RESAMPLE)
    cw, ch = candle.size
    overlap = max(1, round(ch * card.overlap))
    cx, cy = (w - cw) // 2, round(h * 0.88) - ch

    sprite = spiral_image(card.spiral)
    sw = min(round(cw * 1.10 / card.root_width), round(w * 0.94))
    sh = round(sw * sprite.height / sprite.width)
    sx, sy = (w - sw) // 2, cy + overlap - sh
    if sh < 2 or sy < round(h * 0.24):
        raise ValueError("Спираль заходит на верхнюю часть карточки. Уменьшите body_width или измените spiral_root_width.")

    # Keep the protected body opaque; grade only the short connection zone.
    ramp = Image.linear_gradient("L").resize((1, overlap), Image.Resampling.BILINEAR)
    fade = Image.new("L", candle.size, 255)
    fade.paste(ramp.resize((cw, overlap)), (0, 0))
    background = ImageOps.fit(read_image(card.background, "RGB"), SIZE, RESAMPLE).convert("RGBA")
    from visual_fx import integrate
    candle = integrate(candle, background.crop((cx, cy, cx+cw, cy+ch)), sprite, overlap, card.reflection, card.sharpen)
    candle.putalpha(ImageChops.multiply(candle.getchannel("A"), fade))
    shadow = Image.new("L", SIZE)
    center = w // 2 + round(w * card.shadow_offset)
    base = cy + ch
    ImageDraw.Draw(shadow).ellipse((center - cw * 0.54, base - 14, center + cw * 0.54, base + 29), fill=130)
    ink = Image.new("RGBA", SIZE, (15, 10, 8))
    ink.putalpha(shadow.filter(ImageFilter.GaussianBlur(24)))
    background.alpha_composite(ink)
    background.alpha_composite(candle, (cx, cy))

    logo = transparent_image(card.logo)
    logo.thumbnail((round(w * 0.16), round(h * 0.085)), RESAMPLE)
    background.alpha_composite(logo, ((w - logo.width) // 2, round(h * 0.044)))
    styled_text(background, card, card.title, card.title_font, round(h * 0.161), 62)
    styled_text(background, card, card.formula, card.formula_font, round(h * 0.206), 36)

    return background, sprite, (sx, sy, sw, sh)


def video_info(card, sprite):
    def video_stream(path):
        if path.suffix.lower() not in {".mov", ".mp4", ".webm"}:
            raise ValueError(f"Ожидается локальный MOV, MP4 или WebM: {path.name}")
        info = json.loads(lab.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                                   "-show_format", "-show_streams", "-of", "json", path], True).stdout)
        stream = next((s for s in info["streams"] if s["codec_type"] == "video" and
                       not s.get("disposition", {}).get("attached_pic")), None)
        if stream is None:
            raise ValueError(f"В файле нет видеодорожки: {path.name}")
        stream_length = stream.get("duration")
        length = float(info["format"].get("duration", 0) if stream_length in {None, "N/A"} else stream_length)
        return stream, length

    stream, length = video_stream(card.video)
    if not math.isfinite(length) or not 1 <= length <= 180:
        raise ValueError("Длительность видео спирали должна быть от 1 до 180 секунд.")
    width, height = stream["width"], stream["height"]
    if width * sprite.height != height * sprite.width:
        raise ValueError("Видео и PNG спирали должны иметь одинаковые пропорции и расположение основания.")
    decoder = []
    key_black = False
    if card.video_mask is not None:
        mask, mask_length = video_stream(card.video_mask)
        if (width, height) != (mask["width"], mask["height"]) or not math.isfinite(mask_length) or abs(length - mask_length) > 1 / FPS:
            raise ValueError("Видеомаска должна совпадать с видео спирали по размеру и длительности.")
    elif stream.get("tags", {}).get("alpha_mode") == "1" and stream.get("codec_name") in {"vp8", "vp9"}:
        decoder = ["-c:v", "libvpx-vp9" if stream["codec_name"] == "vp9" else "libvpx"]
    elif not stream.get("pix_fmt", "").startswith(("rgba", "argb", "bgra", "abgr", "yuva", "gbrap")):
        key_black = True
    return decoder, length, key_black


def compose_video(card, base, geometry, decoder, length, key_black, target, time=None):
    x, y, w, h = geometry
    seek = ["-ss", str(time)] if time is not None else []
    inputs = ["-loop", "1", "-framerate", str(FPS), "-i", base,
              "-protocol_whitelist", "file", *seek, *decoder, "-i", card.video]
    norm = f"fps={FPS},scale={w}:{h}:flags=lanczos"
    if card.video_mask is None:
        key = ",colorkey=0x000000:0.065:0.18" if key_black else ""
        graph = f"[1:v:0]{norm},format=rgba{key}[spiral]"
    else:
        inputs += ["-protocol_whitelist", "file", *seek, "-i", card.video_mask]
        graph = (f"[1:v:0]{norm},format=rgb24[fg];[2:v:0]{norm},format=gray[alpha];"
                 "[fg][alpha]alphamerge=shortest=1[spiral]")
    graph += (f";[spiral]split[sharp][bloom];[bloom]premultiply=inplace=1,format=gbrp,"
              f"pad={SIZE[0]}:{SIZE[1]}:{x}:{y}:black,gblur=sigma=12[spill];"
              "[0:v]format=gbrp[base];[base][spill]blend=all_mode=screen:all_opacity=0.15:shortest=1[lit];"
              f"[lit][sharp]overlay=x={x}:y={y}:shortest=1:format=rgb[card]")
    output = ["-frames:v", "1", "-q:v", "2", "-threads", "1"] if time is not None else [
        *lab.enc_args("libx264"), "-pix_fmt", "yuv420p", "-t", str(length), "-movflags", "+faststart"]
    lab.ff(["-loglevel", "error", *inputs, "-filter_complex", graph, "-map", "[card]", "-an", *output, target])


def save_card(base, sprite, geometry, target):
    x, y, w, h = geometry
    still = base.copy()
    still.alpha_composite(sprite.resize((w, h), RESAMPLE), (x, y))
    still.convert("RGB").save(target, quality=94, subsampling=0, optimize=True)
    if target.stat().st_size > 10_000_000:
        raise ValueError("Фотокарточка больше 10 МБ.")


def checked_stamp(card):
    approved_source = card.output / "preview.json"
    previews = [card.output / name for name in PREVIEWS]
    if not approved_source.is_file() or not all(path.is_file() for path in previews):
        raise ValueError("Сначала соберите и просмотрите четыре превью.")
    stamp = [card.fingerprint(), [sha256(path) for path in previews]]
    if json.loads(approved_source.read_text(encoding="utf-8")) != stamp:
        raise ValueError("Исходники, настройки или превью изменились. Соберите превью заново.")
    return stamp


def preview(card):
    card.output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=card.output) as directory:
        temp = Path(directory)
        fingerprint = card.fingerprint()
        base, sprite, geometry = scene(card)
        decoder, length, key_black = video_info(card, sprite)
        base.save(temp / "base.png")
        still, *covers = [temp / name for name in PREVIEWS]
        save_card(base, sprite, geometry, still)
        for target, time in zip(covers, (0, length / 2, length - 2 / FPS)):
            compose_video(card, temp / "base.png", geometry, decoder, length, key_black, target, time)
        if card.fingerprint() != fingerprint:
            raise ValueError("Исходники изменились во время сборки превью.")
        lab.write_json(temp / "preview.json", [fingerprint, [sha256(temp / name) for name in PREVIEWS]])
        (card.output / "approved.json").unlink(missing_ok=True)
        for name in (*PREVIEWS, "preview.json"):
            os.replace(temp / name, card.output / name)
    print(f"Фотокарточка и три кадра для проверки: {card.output}")


def approve(card, expected_stamp=None):
    stamp = checked_stamp(card)
    if expected_stamp is not None and stamp != expected_stamp:
        raise ValueError("Предпросмотр изменился. Откройте свежие кадры и утвердите их заново.")
    with tempfile.TemporaryDirectory(dir=card.output) as directory:
        candidate = Path(directory) / "approved.json"
        lab.write_json(candidate, stamp)
        os.replace(candidate, card.output / candidate.name)


def render(card):
    stamp = checked_stamp(card)
    confirmation = card.output / "approved.json"
    if not confirmation.is_file() or json.loads(confirmation.read_text(encoding="utf-8")) != stamp:
        raise ValueError("Сначала утвердите актуальные превью командой approve.")
    delivery = card.output / "delivery"
    if delivery.exists():
        raise ValueError("output/delivery уже существует. Для новой выдачи сохраните предыдущую отдельно.")
    with tempfile.TemporaryDirectory(dir=card.output) as directory:
        temp = Path(directory)
        pair = temp / "delivery"
        pair.mkdir()
        base, sprite, geometry = scene(card)
        decoder, length, key_black = video_info(card, sprite)
        base.save(temp / "base.png")
        save_card(base, sprite, geometry, pair / "card.jpg")
        video = pair / "cover.mp4"
        compose_video(card, temp / "base.png", geometry, decoder, length, key_black, video)
        info = lab.probe(video)
        stream = info["streams"][0]
        if (stream.get("codec_name") != "h264" or (stream["width"], stream["height"]) != SIZE
                or stream["avg_frame_rate"] != f"{FPS}/1" or abs(lab.duration(info) - length) > 2 / FPS
                or video.stat().st_size > 50_000_000):
            raise ValueError("Видео не прошло проверку формата, длительности или предела 50 МБ.")
        if checked_stamp(card) != stamp or not confirmation.is_file() or json.loads(confirmation.read_text(encoding="utf-8")) != stamp:
            raise ValueError("Входные файлы или утверждение изменились во время рендера.")
        pair.rename(delivery)
    print(f"Готовы card.jpg и cover.mp4: {delivery}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Magic Svet Lab · Карточки Wildberries")
    parser.add_argument("command", choices=("mask", "preview", "approve", "render"))
    parser.add_argument("projects", metavar="ПАПКА", nargs="+", type=Path)
    args = parser.parse_args(argv)
    failed = False
    for project in args.projects:
        try:
            if args.command == "mask":
                make_mask(project)
            else:
                {"preview": preview, "approve": approve, "render": render}[args.command](Card(project))
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.CalledProcessError) as exc:
            print(f"{project}: {exc}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
