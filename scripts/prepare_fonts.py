"""Merge split zip volumes under fonts/ and extract .ttf/.otf/.ttc for packaging.
ASCII-only logs so Windows CI (cp1252) does not crash on UnicodeEncodeError.
"""
from __future__ import annotations

import os
import re
import sys
import zipfile
import shutil
from pathlib import Path


def log(msg: str) -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode("ascii"), flush=True)


def find_split_sets(fonts_dir: Path):
    files = [p for p in fonts_dir.iterdir() if p.is_file()]
    groups = {}
    for p in files:
        m = re.match(r"^(.+\.zip)\.(\d{1,3})$", p.name, re.I)
        if m:
            groups.setdefault(m.group(1).lower(), []).append((int(m.group(2)), p))
            continue
        # also engenu.zip.00 style already covered; .z01 rar-style skipped
    result = []
    for items in groups.values():
        items.sort(key=lambda x: x[0])
        result.append([p for _, p in items])
    return result


def merge_parts(parts, out_zip: Path) -> None:
    log(f"Merging {len(parts)} parts -> {out_zip.name}")
    with open(out_zip, "wb") as out:
        for part in parts:
            log(f"  + {part.name} ({part.stat().st_size} bytes)")
            with open(part, "rb") as f:
                shutil.copyfileobj(f, out, length=1024 * 1024)


def extract_fonts(zip_path: Path, dest: Path):
    extracted = []
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                low = info.filename.lower().replace("\\", "/")
                if low.endswith((".ttf", ".otf", ".ttc")):
                    base = os.path.basename(info.filename.replace("\\", "/"))
                    if not base:
                        continue
                    target = dest / base
                    log(f"  extract: {info.filename} -> {base}")
                    with zf.open(info) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    extracted.append(target)
    except zipfile.BadZipFile as e:
        log(f"WARNING: bad zip or incomplete volumes: {e}")
    return extracted


def main() -> int:
    # Force UTF-8 stdout when possible (GitHub Actions / modern Python)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    root = Path(__file__).resolve().parent.parent
    fonts = root / "fonts"
    fonts.mkdir(exist_ok=True)
    log(f"fonts dir: {fonts}")

    existing = list(fonts.glob("*.ttf")) + list(fonts.glob("*.otf")) + list(fonts.glob("*.ttc"))
    if existing:
        log(f"existing font files: {[p.name for p in existing]}")

    splits = find_split_sets(fonts)
    if not splits:
        log("No split volumes (e.g. engenu.zip.00). OK if .ttf/.otf already present.")
        return 0

    for parts in splits:
        first = parts[0].name
        m = re.match(r"^(.+\.zip)\.\d+$", first, re.I)
        out_name = m.group(1) if m else "merged_fonts.zip"
        out_zip = fonts / out_name
        try:
            merge_parts(parts, out_zip)
            got = extract_fonts(out_zip, fonts)
            log(f"extracted fonts: {len(got)}")
            if not got:
                log("WARNING: zip merged but no .ttf/.otf/.ttc inside")
        except Exception as e:
            log(f"FAILED processing volumes: {e}")
            return 1

    final = list(fonts.glob("*.ttf")) + list(fonts.glob("*.otf")) + list(fonts.glob("*.ttc"))
    log(f"final fonts for package: {[p.name for p in final]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
