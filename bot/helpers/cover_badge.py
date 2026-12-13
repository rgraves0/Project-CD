import os
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int):
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    for path in font_candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def add_quality_badge(
    image_path: str,
    quality_text: str,
    output_path: str | None = None,
    position: str = "bottom-right",
) -> str:
    """
    Cover image ပေါ်တွင် quality badge ထည့်ပြီး ပုံအသစ်တစ်ခု ဖန်တီးသည်။
    မူရင်း image_path ကို မပြင်ဘဲ output_path သို့ သိမ်းသည်။
    """
    if not image_path or not os.path.exists(image_path) or not quality_text:
        return image_path

    if not output_path:
        base, _ = os.path.splitext(image_path)
        output_path = f"{base}_badge.jpg"

    with Image.open(image_path) as img:
        rgba = img.convert("RGBA")
        w, h = rgba.size

        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        font_size = max(16, int(min(w, h) * 0.04))
        font = _load_font(font_size)

        label = str(quality_text).strip()
        bbox = draw.textbbox((0, 0), label, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        pad_x = max(10, int(font_size * 0.55))
        pad_y = max(6, int(font_size * 0.35))
        margin = max(12, int(min(w, h) * 0.03))

        box_w = text_w + pad_x * 2
        box_h = text_h + pad_y * 2

        if position == "bottom-left":
            x1 = margin
            y1 = h - margin - box_h
        elif position == "top-right":
            x1 = w - margin - box_w
            y1 = margin
        elif position == "top-left":
            x1 = margin
            y1 = margin
        else:  # bottom-right
            x1 = w - margin - box_w
            y1 = h - margin - box_h

        x2 = x1 + box_w
        y2 = y1 + box_h
        radius = max(8, int(box_h * 0.25))

        draw.rounded_rectangle(
            [x1, y1, x2, y2],
            radius=radius,
            fill=(15, 18, 24, 215),
            outline=(255, 255, 255, 70),
            width=1,
        )

        text_x = x1 + pad_x - bbox[0]
        text_y = y1 + pad_y - bbox[1]
        draw.text((text_x, text_y), label, font=font, fill=(255, 255, 255, 255))

        combined = Image.alpha_composite(rgba, overlay).convert("RGB")
        combined.save(output_path, "JPEG", quality=92)

    return output_path
