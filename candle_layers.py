"""Aligned mattes for an original candle plate. No RGB-based body keying."""
from fractions import Fraction


ROLES = ("candle_body", "candle_flame", "candle_glow")


def rate(stream):
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            value = Fraction(stream.get(key, "0/1"))
        except (ValueError, ZeroDivisionError, TypeError):
            continue
        if value > 0:
            return value
    raise ValueError("Не удалось определить частоту кадров видео свечи или маски.")


def validate(info):
    source = info["candle"]
    stream = source["stream"]
    size = (stream["width"], stream["height"])
    source_rate = rate(stream)
    for role in ROLES:
        mask = info.get(role)
        if not mask:
            continue
        matte = mask["stream"]
        if (matte["width"], matte["height"]) != size:
            raise ValueError(f"Маска {role} должна совпадать с видео свечи по размеру кадра.")
        if mask["duration"] is not None and (rate(matte) != source_rate or
                abs(mask["duration"] - source["duration"]) > float(1 / source_rate) + 0.001):
            raise ValueError(f"У маски {role} должны быть те же FPS и длительность, что у видео свечи.")


def inputs(files, info, first_index, seek=0):
    args, labels = [], {}
    for role in ROLES:
        if not files.get(role):
            continue
        media = info[role]
        if media["duration"] is None:
            fps = str(rate(info["candle"]["stream"]))
            args.extend(["-f", "image2", "-loop", "1", "-framerate", fps])
        elif seek:
            args.extend(["-ss", seek])
        labels[role] = f"{first_index + len(labels)}:v"
        args.extend(["-i", files[role]])
    return args, labels


def graph(candle, labels, frame, placement, fps, retime, preroll, illuminated):
    w, h = frame
    cw, ch, x, y = placement
    # One cloned source frame covers the final interval even for minutes of retiming.
    timing = f"trim=start={preroll:.9f},tpad=stop_mode=clone:stop=1,setpts=(PTS-STARTPTS)*{retime:.12f},fps={fps}"
    scale = f"scale={cw}:{ch},setsar=1"
    body = labels["candle_body"]
    flame = labels["candle_flame"]
    glow = labels.get("candle_glow")
    parts = [
        f"[{candle}]{timing},{scale},format=gbrp,split=3[bodyrgb][flamergb][lightrgb]",
        # Median rejects isolated flashes/holes in the matte. This never filters candle RGB or flame timing.
        f"[{body}]{scale},format=gray,tmedian=radius=1,{timing},"
        "lut=y='if(gte(val,160),255,if(lte(val,24),0,(val-24)*255/136))'[bodymask]",
        f"[{flame}]{scale},format=gray,{timing}[flamemask]",
        f"[{illuminated}]split[scene][lightref];[lightref]crop={cw}:{ch}:{x}:{y},"
        f"gblur=sigma={max(4, cw / 28):.3f},split[relight][wrapscene]",
        "[bodyrgb][relight]blend=all_mode=softlight:all_opacity=0.28:shortest=1[shadedwax]",
    ]
    if glow:
        parts.append(f"[{glow}]{scale},format=gray,tmedian=radius=1,{timing}[lightmask]")
        body_alpha = "bodymask"
    else:
        parts.append("[bodymask]split[bodyalpha][lightguard];[lightguard]negate[lightmask]")
        body_alpha = "bodyalpha"
    parts.extend((
        f"[{body_alpha}]split=3[bodyfill][edgeraw][edgeinside]",
        "[edgeinside]erosion,erosion[eroded]",
        "[edgeraw][eroded]blend=all_expr='max(A-B,0)',gblur=sigma=1.5,lut=y='val*0.48'[wrapalpha]",
        "[shadedwax][wrapscene][wrapalpha]maskedmerge[wrappedwax]",
        f"color=c=black:s={cw}x{ch}:r={fps},format=gbrp[lightblack]",
        f"[lightblack][lightrgb][lightmask]maskedmerge,pad={w}:{h}:{x}:{y}:black[light]",
        "[scene][light]blend=all_mode=screen:shortest=1[emission]",
        "[wrappedwax][bodyfill]alphamerge=shortest=1[bodylayer]",
        "[flamergb][flamemask]alphamerge=shortest=1[flamelayer]",
        f"[emission][bodylayer]overlay=x={x}:y={y}:format=rgb:shortest=1[bodyon]",
        f"[bodyon][flamelayer]overlay=x={x}:y={y}:format=rgb:shortest=1,format=yuv420p",
    ))
    return ";".join(parts)
