#!/usr/bin/env python3
"""生成 Bparse 应用图标（需要 Pillow）。

用法：python tools/generate_icon.py
输出：assets/bparse.ico、assets/bparse-*.png
"""

import os

try:
    from PIL import Image, ImageDraw, ImageFilter
    import numpy as np
except ImportError as exc:  # pragma: no cover - 仅开发工具
    raise SystemExit("需要 Pillow 与 numpy 才能重新生成图标") from exc


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET_DIR = os.path.join(ROOT, "assets")

CANVAS = 1024
SCALE = 2  # 先以 2 倍画布绘制，再缩小得到平滑边缘
W = CANVAS * SCALE


def px(value):
    return int(round(value * SCALE))


def rounded_mask():
    mask = Image.new("L", (W, W), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        (px(22), px(22), px(1002), px(1002)), radius=px(228), fill=255,
    )
    return mask


def gradient_background():
    yy, xx = np.mgrid[0:W, 0:W].astype(np.float32)
    t = np.clip((xx + yy) / (2.0 * (W - 1)), 0.0, 1.0)

    stops = [
        (0.0, (255, 112, 164)),
        (0.48, (154, 97, 255)),
        (1.0, (32, 181, 244)),
    ]
    rgb = np.zeros((W, W, 3), dtype=np.float32)
    for channel in range(3):
        rgb[..., channel] = np.interp(
            t, [stop[0] for stop in stops],
            [stop[1][channel] for stop in stops],
        )
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


def sheen_overlay():
    """左上柔光 + 右下轻微压暗，给纯渐变增加一点玻璃质感。"""
    yy, xx = np.mgrid[0:W, 0:W].astype(np.float32)
    diagonal = np.clip((xx + yy) / (2.0 * (W - 1)), 0.0, 1.0)
    light = np.clip(1.0 - diagonal * 2.1, 0.0, 1.0) * 72
    dark = np.clip((diagonal - 0.62) / 0.38, 0.0, 1.0) * 34
    alpha = np.clip(light + dark, 0, 255).astype(np.uint8)
    overlay = np.zeros((W, W, 4), dtype=np.uint8)
    overlay[..., :3] = 255
    overlay[..., 3] = alpha
    # 右下部分改用深色叠加
    dark_mask = diagonal > 0.62
    overlay[dark_mask, :3] = (38, 26, 95)
    overlay[..., 3] = alpha
    return Image.fromarray(overlay, "RGBA")


def glyph_mask():
    mask = Image.new("L", (W, W), 0)
    draw = ImageDraw.Draw(mask)

    # 下载箭头杆
    draw.rounded_rectangle(
        (px(466), px(208), px(558), px(598)), radius=px(46), fill=255,
    )

    # 箭头折线（圆头、圆角）
    points = [(px(334), px(466)), (px(512), px(644)), (px(690), px(466))]
    width = px(88)
    draw.line(points, fill=255, width=width, joint="curve")
    radius = width // 2
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)

    # 托盘：大圆角矩形描边去掉上边，形成开放的“收纳槽”
    tray = Image.new("L", (W, W), 0)
    tray_draw = ImageDraw.Draw(tray)
    tray_draw.rounded_rectangle(
        (px(238), px(664), px(786), px(888)), radius=px(108),
        outline=255, width=px(84),
    )
    tray_draw.rectangle((px(332), px(610), px(692), px(748)), fill=0)
    mask = Image.fromarray(
        np.maximum(np.asarray(mask), np.asarray(tray)), "L",
    )
    return mask


def compose_icon():
    mask = rounded_mask()
    background = gradient_background()
    background = Image.alpha_composite(background, sheen_overlay())

    icon = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    icon.paste(background, (0, 0), mask)

    glyph = glyph_mask()

    # 柔和投影，让白色符号更立体
    shadow_alpha = Image.new("L", (W, W), 0)
    shadow_alpha.paste(glyph, (0, px(14)))
    shadow_alpha = shadow_alpha.filter(ImageFilter.GaussianBlur(px(14)))
    shadow_alpha = shadow_alpha.point(lambda value: int(value * 0.22))
    shadow = Image.new("RGBA", (W, W), (31, 20, 88, 255))
    shadow.putalpha(shadow_alpha)
    shadow.putalpha(Image.composite(shadow_alpha, Image.new("L", (W, W), 0), mask))
    icon = Image.alpha_composite(icon, shadow)

    white = Image.new("RGBA", (W, W), (255, 255, 255, 255))
    icon.paste(white, (0, 0), glyph)

    # 顶部内高光边线
    highlight = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    hdraw = ImageDraw.Draw(highlight)
    hdraw.rounded_rectangle(
        (px(28), px(28), px(996), px(996)), radius=px(222),
        outline=(255, 255, 255, 52), width=px(4),
    )
    icon = Image.alpha_composite(icon, highlight)
    return icon.resize((CANVAS, CANVAS), Image.LANCZOS)


def main():
    os.makedirs(ASSET_DIR, exist_ok=True)
    icon = compose_icon()

    for size in (16, 32, 48, 64, 128, 256):
        resized = icon.resize((size, size), Image.LANCZOS)
        resized.save(os.path.join(ASSET_DIR, f"bparse-{size}.png"))

    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                 (128, 128), (256, 256)]
    ico_base = icon.resize((256, 256), Image.LANCZOS)
    ico_base.save(
        os.path.join(ASSET_DIR, "bparse.ico"),
        format="ICO", sizes=ico_sizes,
    )
    print(f"图标已生成: {ASSET_DIR}")


if __name__ == "__main__":
    main()
