
"""Load fonts under fonts/ and pick a QFont that can draw a given codepoint.

UI text must stay on a CJK UI font (YaHei/Segoe). Yi fonts are only for
glyph display (ghost / list char), with font-merging so Chinese still works.
"""
from __future__ import annotations

import os
import sys
from functools import lru_cache

from PyQt6.QtGui import QFont, QFontDatabase, QRawFont, QFontMetrics


def _fonts_dirs() -> list[str]:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    dirs = [
        os.path.join(base, "fonts"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts"),
    ]
    return [d for d in dirs if os.path.isdir(d)]


@lru_cache(maxsize=1)
def register_all_fonts() -> list[tuple[str, str, int]]:
    """[(path, family, font_id), ...]"""
    registered = []
    for d in _fonts_dirs():
        for name in sorted(os.listdir(d)):
            if not name.lower().endswith((".ttf", ".otf", ".ttc")):
                continue
            path = os.path.join(d, name)
            try:
                fid = QFontDatabase.addApplicationFont(path)
                if fid >= 0:
                    for fam in QFontDatabase.applicationFontFamilies(fid):
                        registered.append((path, fam, fid))
            except Exception as e:
                print(f"font register fail {path}: {e}")
    return registered


def ui_font(pixel_size: int = 13, bold: bool = False) -> QFont:
    """Normal interface font — always CJK-capable, never pure Yi-only."""
    f = QFont()
    f.setFamilies(["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "Segoe UI Symbol", "Segoe UI Emoji", "Noto Sans CJK SC", "Sans Serif"])
    f.setPixelSize(pixel_size)
    if bold:
        f.setWeight(QFont.Weight.Bold)
    # allow merging
    f.setStyleStrategy(QFont.StyleStrategy.PreferDefault)
    return f


def font_for_char(ch: str, pixel_size: int = 48, preferred_file: str | None = None, *, for_ui_mix: bool = False) -> QFont:
    """
    Font for drawing one ancient-Yi character.
    for_ui_mix=True: Yi family first, then YaHei — list rows that mix char + Chinese/hex.
    for_ui_mix=False: preferred for canvas ghost (still allows merge as fallback).
    """
    register_all_fonts()
    yi_families: list[str] = []
    if preferred_file:
        for path, fam, _ in register_all_fonts():
            if os.path.basename(path).lower() == preferred_file.lower():
                yi_families.append(fam)
    for path, fam, _ in register_all_fonts():
        if fam not in yi_families:
            yi_families.append(fam)

    cjk = ["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "Segoe UI Symbol", "Segoe UI Emoji", "Noto Sans CJK SC"]
    if for_ui_mix:
        families = yi_families + cjk
    else:
        # canvas: try exact coverage first
        families = yi_families + cjk

    cp = ord(ch[0]) if ch else 0
    for fam in yi_families:
        f = QFont(fam)
        f.setPixelSize(pixel_size)
        # Do NOT use NoFontMerging — that caused Chinese tofu when font applied to mixed labels
        f.setStyleStrategy(QFont.StyleStrategy.PreferOutline)
        try:
            raw = QRawFont.fromFont(f)
            if raw.isValid() and raw.supportsCharacter(cp):
                if for_ui_mix:
                    f.setFamilies([fam] + cjk)
                return f
        except Exception:
            pass
        try:
            fm = QFontMetrics(f)
            if fm.inFontUcs4(cp):
                if for_ui_mix:
                    f.setFamilies([fam] + cjk)
                return f
        except Exception:
            try:
                if QFontMetrics(f).inFont(ch[0]):
                    if for_ui_mix:
                        f.setFamilies([fam] + cjk)
                    return f
            except Exception:
                continue

    f = QFont()
    f.setFamilies((yi_families[:1] if yi_families else []) + cjk)
    f.setPixelSize(pixel_size)
    return f


def clear_font_cache():
    register_all_fonts.cache_clear()
