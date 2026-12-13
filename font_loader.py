"""Load all fonts under fonts/ and resolve a QFont that can render a given codepoint."""
from __future__ import annotations

import os
import sys
from functools import lru_cache

from PyQt6.QtGui import QFont, QFontDatabase, QRawFont, QFontMetrics
from PyQt6.QtCore import QByteArray


def _fonts_dirs() -> list[str]:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    dirs = [
        os.path.join(base, "fonts"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts"),
    ]
    return [d for d in dirs if os.path.isdir(d)]


@lru_cache(maxsize=1)
def register_all_fonts() -> list[tuple[str, str, int]]:
    """
    Returns list of (path, family_name, font_id).
    Registers every ttf/otf/ttc into the application font database.
    """
    registered = []
    for d in _fonts_dirs():
        for name in sorted(os.listdir(d)):
            if not name.lower().endswith((".ttf", ".otf", ".ttc")):
                continue
            path = os.path.join(d, name)
            try:
                # TTC may need fontNumber loop — try 0..15
                if name.lower().endswith(".ttc"):
                    for i in range(16):
                        fid = QFontDatabase.addApplicationFont(path) if i == 0 else -1
                        # Qt addApplicationFont loads all faces in TTC typically
                        if i == 0 and fid >= 0:
                            for fam in QFontDatabase.applicationFontFamilies(fid):
                                registered.append((path, fam, fid))
                        break
                else:
                    fid = QFontDatabase.addApplicationFont(path)
                    if fid >= 0:
                        for fam in QFontDatabase.applicationFontFamilies(fid):
                            registered.append((path, fam, fid))
            except Exception as e:
                print(f"font register fail {path}: {e}")
    return registered


def font_for_char(ch: str, pixel_size: int = 48, preferred_file: str | None = None) -> QFont:
    """
    Pick a registered font that has a glyph for ch.
    preferred_file: basename of font that provided this char in cmap (from yi_chars).
    """
    register_all_fonts()
    families_order: list[str] = []
    if preferred_file:
        for path, fam, _ in register_all_fonts():
            if os.path.basename(path).lower() == preferred_file.lower():
                families_order.append(fam)
    for path, fam, _ in register_all_fonts():
        if fam not in families_order:
            families_order.append(fam)
    # Also try common fallbacks
    for fam in ("Microsoft Yi Baiti", "Segoe UI Symbol", "Segoe UI"):
        if fam not in families_order:
            families_order.append(fam)

    cp = ord(ch[0]) if ch else 0
    for fam in families_order:
        f = QFont(fam)
        f.setPixelSize(pixel_size)
        f.setStyleStrategy(QFont.StyleStrategy.PreferOutline | QFont.StyleStrategy.NoFontMerging)
        # Check coverage via QRawFont
        try:
            raw = QRawFont.fromFont(f)
            if raw.isValid() and raw.supportsCharacter(cp):
                return f
        except Exception:
            pass
        # fallback: QFontMetrics inBox
        try:
            fm = QFontMetrics(f)
            if fm.inFontUcs4(cp):
                return f
        except Exception:
            try:
                if fm.inFont(ch[0]):
                    return f
            except Exception:
                continue
    # Last resort: first registered family
    if families_order:
        f = QFont(families_order[0])
        f.setPixelSize(pixel_size)
        return f
    f = QFont()
    f.setPixelSize(pixel_size)
    return f


def clear_font_cache():
    register_all_fonts.cache_clear()
