"""
古彝文字符表：从 fonts/ 目录中的 TTF/OTF 读取 cmap（不含凉山规范彝文硬编码表）。
两个古彝文字体需一起使用，字符集合并去重。
"""
from __future__ import annotations

import os
import sys
from functools import lru_cache


def _fonts_dirs() -> list[str]:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    dirs = [
        os.path.join(base, "fonts"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts"),
    ]
    return [d for d in dirs if os.path.isdir(d)]


def list_font_files() -> list[str]:
    out = []
    for d in _fonts_dirs():
        for name in sorted(os.listdir(d)):
            if name.lower().endswith((".ttf", ".otf", ".ttc")):
                out.append(os.path.join(d, name))
    return out


@lru_cache(maxsize=1)
def get_all_yi_characters() -> list[dict]:
    """
    返回 [{char, hex, code, pinyin, source_font}, ...]
    pinyin 字段对古彝文无标准读音时填空或码位提示。
    """
    chars: dict[int, dict] = {}
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        return _fallback_empty()

    for path in list_font_files():
        try:
            font = TTFont(path, fontNumber=0)
            cmap = font.getBestCmap() or {}
            fname = os.path.basename(path)
            for cp, gname in cmap.items():
                if cp < 32:
                    continue
                # 跳过常见 ASCII 控制与仅空白
                if cp in (0xFFFE, 0xFFFF):
                    continue
                if cp not in chars:
                    ch = chr(cp) if cp <= 0x10FFFF else ""
                    if not ch:
                        continue
                    chars[cp] = {
                        "char": ch,
                        "hex": f"{cp:04X}" if cp <= 0xFFFF else f"{cp:05X}",
                        "code": f"U+{cp:04X}" if cp <= 0xFFFF else f"U+{cp:05X}",
                        "pinyin": "",
                        "source_font": fname,
                        "cp": cp,
                    }
            font.close()
        except Exception as e:
            print(f"load font {path}: {e}")
            continue

    if not chars:
        return _fallback_empty()

    ordered = [chars[k] for k in sorted(chars.keys())]
    return ordered


def _fallback_empty() -> list[dict]:
    """无字体时返回空列表，UI 提示用户放入 fonts/。"""
    return []


def character_count() -> int:
    return len(get_all_yi_characters())


def clear_char_cache():
    get_all_yi_characters.cache_clear()
