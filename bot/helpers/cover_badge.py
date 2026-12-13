import os
from typing import Optional
from PIL import Image, ImageDraw, ImageFont
from pathvalidate import sanitize_filename

from bot.logger import LOGGER

BADGE_CONFIG = {
    "enabled": True,
    "position": "bottom-right",  # bottom-right, bottom-left, top-right, top-left
    "jpeg_quality": 92,
    "suffix": "_qbadge",
}


def _load_font(size: int):
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    for path in font_candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _safe_output_path(image_path: str, output_path: Optional[str] = None) -> str:
    src_abs = os.path.abspath(image_path)
    src_dir = os.path.dirname(src_abs)

    if output_path:
        out_abs = os.path.abspath(output_path)
        out_dir = os.path.dirname(out_abs)
        # Prevent path traversal outside source directory unless explicitly in same tree
        if os.path.commonpath([src_dir, out_dir]) != src_dir:
            safe_name = sanitize_filename(os.path.basename(out_abs)) or "cover_badge.jpg"
            return os.path.join(src_dir, safe_name)
        return out_abs

    base_name, _ = os.path.splitext(os.path.basename(src_abs))
    safe_base = sanitize_filename(base_name) or "cover"
    suffix = sanitize_filename(str(BADGE_CONFIG.get("suffix", "_qbadge"))) or "_qbadge"
    return os.path.join(src_dir, f"{safe_base}{suffix}.jpg")


def add_quality_badge(
    image_path: str,
    quality_text: str,
    output_path: Optional[str] = None,
    position: Optional[str] = None,
) -> str:
    """
    Cover image ပေါ်တွင် quality badge ထည့်ပြီး ပုံအသစ်တစ်ခု ဖန်တီးသည်။
    မူရင်း image_path ကို မထိခိုက်စေဘဲ ဖန်တီးထားသော ပုံလမ်းကြောင်းကို ပြန်ပေးသည်။
    """
    if not BADGE_CONFIG.get("enabled", True):
        return image_path

    if not image_path or not os.path.isfile(image_path):
        return image_path

    label = str(quality_text or "").strip()
    if not label:
        return image_path

    target_pos = str(position or BADGE_CONFIG.get("position", "bottom-right")).strip().lower()
    out_file = _safe_output_path(image_path, output_path)

    try:
        with Image.open(image_path) as img:
            rgba = img.convert("RGBA")
            w, h = rgba.size
            if w <= 0 or h <= 0:
                return image_path

            overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)

            font_size = max(16, int(min(w, h) * 0.04))
            font = _load_font(font_size)

            clean_label = label[:40]
            bbox = draw.textbbox((0, 0), clean_label, font=font)
            text_w = max(1, bbox[2] - bbox[0])
            text_h = max(1, bbox[3] - bbox[1])

            pad_x = max(10, int(font_size * 0.55))
            pad_y = max(6, int(font_size * 0.35))
            margin = max(12, int(min(w, h) * 0.03))

            box_w = text_w + pad_x * 2
            box_h = text_h + pad_y * 2

            if target_pos == "bottom-left":
                x1 = margin
                y1 = h - margin - box_h
            elif target_pos == "top-right":
                x1 = w - margin - box_w
                y1 = margin
            elif target_pos == "top-left":
                x1 = margin
                y1 = margin
            else:
                x1 = w - margin - box_w
                y1 = h - margin - box_h

            x1 = max(0, min(x1, max(0, w - box_w)))
            y1 = max(0, min(y1, max(0, h - box_h)))
            x2 = x1 + box_w
            y2 = y1 + box_h
            radius = max(6, int(box_h * 0.25))

            draw.rounded_rectangle(
                [x1, y1, x2, y2],
                radius=radius,
                fill=(15, 18, 24, 215),
                outline=(255, 255, 255, 75),
                width=1,
            )

            text_x = x1 + pad_x - bbox[0]
            text_y = y1 + pad_y - bbox[1]
            draw.text((text_x, text_y), clean_label, font=font, fill=(255, 255, 255, 255))

            combined = Image.alpha_composite(rgba, overlay).convert("RGB")
            jpeg_q = int(BADGE_CONFIG.get("jpeg_quality", 92))
            combined.save(out_file, "JPEG", quality=max(60, min(100, jpeg_q)))

        return out_file
    except Exception as e:
        LOGGER.error(f"COVER-BADGE: Failed to add badge on {image_path}: {e}")
        return image_path


def install_auto_cover_hook() -> bool:
    """
    ရှိပြီးသား message.py ကို မပြင်ဘဲ send_message(itype='pic') မှာ quality badge
    အလိုအလျောက် ထည့်ပေးနိုင်ရန် Runtime Hook တပ်ဆင်ခြင်း (Idempotent)။
    """
    try:
        from bot.helpers import message as msg_helper
        from bot.helpers.token_pricing import format_quality_label

        if getattr(msg_helper.send_message, "_qbadge_hooked", False):
            return True

        orig_send_message = msg_helper.send_message

        async def wrapped_send_message(
            user,
            item,
            itype="text",
            caption=None,
            markup=None,
            chat_id=None,
            meta=None,
        ):
            updated_item = item
            if itype == "pic" and isinstance(item, str) and os.path.isfile(item):
                quality_val = None
                if isinstance(meta, dict):
                    quality_val = meta.get("quality")
                if not quality_val and isinstance(caption, str):
                    for line in caption.splitlines():
                        if "quality" in line.lower() and ":" in line:
                            quality_val = line.split(":", 1)[1].strip()
                            break
                if quality_val:
                    label = format_quality_label(quality_val)
                    updated_item = add_quality_badge(item, label)

            return await orig_send_message(
                user,
                updated_item,
                itype=itype,
                caption=caption,
                markup=markup,
                chat_id=chat_id,
                meta=meta,
            )

        wrapped_send_message._qbadge_hooked = True  # type: ignore[attr-defined]
        msg_helper.send_message = wrapped_send_message
        return True
    except Exception as e:
        LOGGER.error(f"COVER-BADGE: Failed to install auto hook: {e}")
        return False


# Module import ဖြစ်တာနဲ့ Hook ကို အလိုအလျောက် တပ်ဆင်ရန် ကြိုးစားမည်
install_auto_cover_hook()
