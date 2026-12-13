"""书写数量 → 颜色档位（与 Android 一致）"""
from __future__ import annotations

# (min_inclusive, max_inclusive or None, key, emoji, name_zh, hex_color)
LEVELS = [
    (0, 0, "zero", "⚫", "灰色", "#8C8C8C"),
    (1, 9, "red", "🔴", "红色", "#FF4D4F"),
    (10, 29, "orange", "🟡", "橙黄", "#FAAD14"),
    (30, 49, "green", "🟢", "绿色", "#52C41A"),
    (50, 99, "blue", "🔵", "蓝色", "#1890FF"),
    (100, None, "purple", "🟣", "紫色", "#722ED1"),
]


def level_for_count(n: int) -> dict:
    n = max(0, int(n))
    for lo, hi, key, emoji, name, color in LEVELS:
        if hi is None:
            if n >= lo:
                return {"key": key, "emoji": emoji, "name": name, "color": color, "lo": lo, "hi": hi, "label": f"{emoji}≥{lo}"}
        elif lo <= n <= hi:
            if lo == 0 and hi == 0:
                lab = f"{emoji}0份"
            else:
                lab = f"{emoji}{lo}-{hi}"
            return {"key": key, "emoji": emoji, "name": name, "color": color, "lo": lo, "hi": hi, "label": lab}
    return {"key": "zero", "emoji": "⚫", "name": "灰色", "color": "#8C8C8C", "lo": 0, "hi": 0, "label": "⚫0份"}


def filter_label(key: str) -> str:
    for lo, hi, k, emoji, name, color in LEVELS:
        if k == key:
            if hi is None:
                return f"{emoji}≥{lo}"
            if lo == 0:
                return f"{emoji}0份"
            return f"{emoji}{lo}-{hi}"
    return "全部"


def color_name_for_filename(n: int) -> str:
    return level_for_count(n)["name"]


def global_min_level_name(counts: dict[str, int]) -> str | None:
    """若 1165 字每个都达到同一最低档及以上，返回该档中文色名；否则 None。
    规则：取所有字 count 的最小值所在档的 name。
    """
    if len(counts) < 1165:
        return None
    if any(v < 0 for v in counts.values()):
        return None
    mn = min(counts.values()) if counts else 0
    # 需要恰好 1165 个键
    return level_for_count(mn)["name"]
