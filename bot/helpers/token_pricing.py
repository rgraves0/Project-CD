import re


def get_token_cost(quality_value, default_16bit: int = 10, default_24bit: int = 20) -> int:
    """
    Quality string / tier value အပေါ်မူတည်ပြီး Token ပမာဏ ပြန်ထုတ်ပေးသည်။
    - 24-bit (သို့မဟုတ် Tidal MAX / Hi-Res) -> 20 Tokens
    - 16-bit (သို့မဟုတ် Tidal HIGH / LOSSLESS / CD Quality) -> 10 Tokens
    """
    if not quality_value:
        return default_16bit

    q = str(quality_value).strip().lower()

    # Tidal tier names
    if q in ("max", "hi-res", "hires", "hi_res", "24-bit", "24bit"):
        return default_24bit

    if q in ("high", "lossless", "cd", "16-bit", "16bit", "320k"):
        return default_16bit

    # Qobuz / bit-depth string patterns like "24B - 96k", "24-bit / 192kHz", "16B - 44.1k"
    bit_match = re.search(r"\b(16|24)\s*(?:b|bit)?\b", q)
    if bit_match:
        bit_depth = int(bit_match.group(1))
        return default_24bit if bit_depth >= 24 else default_16bit

    if "24" in q:
        return default_24bit

    return default_16bit


def format_quality_label(quality_value) -> str:
    """
    Post / Display အတွက် ရှင်းလင်းတဲ့ Quality label ပြန်ထုတ်ပေးသည်။
    """
    if not quality_value:
        return "16-Bit Lossless"

    raw = str(quality_value).strip()
    low = raw.lower()

    if low == "max":
        return "MAX (24-Bit)"
    if low in ("high", "lossless"):
        return f"{raw.upper()} (16-Bit)"

    return raw
