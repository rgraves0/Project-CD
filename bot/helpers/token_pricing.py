import re
from typing import Any, Dict

# =====================================================================
# CENTRAL TOKEN & QUALITY CONFIG (Update တွေ လုပ်ရင် ဒီနေရာမှာပဲ ပြင်ပါ)
# =====================================================================
PRICING_VERSION = "2026.12-v1"

TOKEN_RATES: Dict[str, int] = {
    "16bit": 10,
    "24bit": 20,
}


def get_token_cost(
    quality_value: Any,
    default_16bit: int = TOKEN_RATES["16bit"],
    default_24bit: int = TOKEN_RATES["24bit"],
) -> int:
    """
    Quality string / tier value အပေါ်မူတည်ပြီး Token ပမာဏ တွက်ချက်သည်။
    - 24-bit (သို့ Tidal MAX / Hi-Res) -> 20 Tokens
    - 16-bit (သို့ Tidal HIGH / LOSSLESS / CD Quality) -> 10 Tokens
    """
    try:
        bit_16 = max(1, int(default_16bit))
        bit_24 = max(bit_16, int(default_24bit))
    except (TypeError, ValueError):
        bit_16, bit_24 = 10, 20

    if quality_value is None:
        return bit_16

    q = str(quality_value).strip().lower()
    if not q:
        return bit_16

    # Explicit Tidal tiers
    if q in ("max", "hi-res", "hires", "hi_res", "24-bit", "24bit", "24"):
        return bit_24

    if q in ("high", "lossless", "cd", "16-bit", "16bit", "16", "320k"):
        return bit_16

    # Qobuz / bit-depth formats like "24B - 96k", "24-bit / 192kHz", "16B - 44.1k"
    bit_match = re.search(r"\b(16|24)\s*(?:b|bit)?\b", q)
    if bit_match:
        depth = int(bit_match.group(1))
        return bit_24 if depth >= 24 else bit_16

    if "24" in q:
        return bit_24

    return bit_16


def format_quality_label(quality_value: Any) -> str:
    """
    Post / Display အတွက် ရှင်းလင်းတဲ့ Quality label ပြန်ထုတ်ပေးသည်။
    """
    if quality_value is None or not str(quality_value).strip():
        return "16-Bit Lossless"

    raw = str(quality_value).strip()
    low = raw.lower()

    if low == "max":
        return "MAX (24-Bit)"
    if low in ("high", "lossless"):
        return f"{raw.upper()} (16-Bit)"

    return raw


def build_task_completion_payload(
    link_id: Any = None,
    provider_album_id: Any = None,
    title: str = "",
    status: str = "done",
    quality: Any = None,
) -> Dict[str, Any]:
    """
    auto_downloader.py ၏ mark_task_done payload ကို လုံခြုံစွာ တည်ဆောက်ပေးသည်။
    """
    safe_title = str(title or "")[:300]
    safe_status = str(status or "done").strip().lower()
    if safe_status not in ("done", "failed", "skipped"):
        safe_status = "done"

    payload: Dict[str, Any] = {
        "link_id": link_id,
        "provider_album_id": provider_album_id,
        "title": safe_title,
        "status": safe_status,
        "pricing_version": PRICING_VERSION,
    }

    if quality is not None and str(quality).strip():
        q_str = str(quality).strip()[:100]
        payload["quality"] = q_str
        payload["quality_label"] = format_quality_label(q_str)
        payload["token_cost"] = get_token_cost(q_str)

    return payload


def update_token_rates(bit_16: int | None = None, bit_24: int | None = None) -> Dict[str, int]:
    """
    Runtime မှာ Token နှုန်းထားများကို လုံခြုံစွာ update လုပ်ရန် Helper function။
    """
    if bit_16 is not None:
        TOKEN_RATES["16bit"] = max(1, int(bit_16))
    if bit_24 is not None:
        TOKEN_RATES["24bit"] = max(TOKEN_RATES["16bit"], int(bit_24))
    return dict(TOKEN_RATES)
