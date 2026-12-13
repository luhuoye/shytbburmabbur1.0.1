"""合并 fonts/ 分卷包并解压字体，供打包使用。"""
from __future__ import annotations
import os, re, sys, zipfile, shutil
from pathlib import Path

def find_split_sets(fonts_dir: Path):
    files = [p for p in fonts_dir.iterdir() if p.is_file()]
    groups = {}
    for p in files:
        m = re.match(r"^(.+\.zip)\.(\d{1,3})$", p.name, re.I)
        if m:
            groups.setdefault(m.group(1).lower(), []).append((int(m.group(2)), p))
    result = []
    for items in groups.values():
        items.sort(key=lambda x: x[0])
        result.append([p for _, p in items])
    return result

def merge_parts(parts, out_zip: Path):
    print(f"合并 {len(parts)} 个分卷 -> {out_zip.name}")
    with open(out_zip, "wb") as out:
        for part in parts:
            print(f"  + {part.name} ({part.stat().st_size} bytes)")
            with open(part, "rb") as f:
                shutil.copyfileobj(f, out, length=1024 * 1024)

def extract_fonts(zip_path: Path, dest: Path):
    extracted = []
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                low = info.filename.lower()
                if low.endswith((".ttf", ".otf", ".ttc")):
                    base = os.path.basename(info.filename)
                    target = dest / base
                    print(f"  解压: {info.filename} -> {base}")
                    with zf.open(info) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    extracted.append(target)
    except zipfile.BadZipFile as e:
        print(f"警告: zip 无效或分卷不完整: {e}")
    return extracted

def main():
    root = Path(__file__).resolve().parent.parent
    fonts = root / "fonts"
    fonts.mkdir(exist_ok=True)
    print(f"fonts: {fonts}")
    existing = list(fonts.glob("*.ttf")) + list(fonts.glob("*.otf")) + list(fonts.glob("*.ttc"))
    if existing:
        print(f"已有字体: {[p.name for p in existing]}")
    splits = find_split_sets(fonts)
    if not splits:
        print("未发现分卷（如 engenu.zip.00）。有 .ttf/.otf 可直接打包。")
        return 0
    for parts in splits:
        first = parts[0].name
        m = re.match(r"^(.+\.zip)\.\d+$", first, re.I)
        out_name = m.group(1) if m else "merged_fonts.zip"
        out_zip = fonts / out_name
        try:
            merge_parts(parts, out_zip)
            got = extract_fonts(out_zip, fonts)
            print(f"解压字体数: {len(got)}")
        except Exception as e:
            print(f"失败: {e}")
            return 1
    final = list(fonts.glob("*.ttf")) + list(fonts.glob("*.otf")) + list(fonts.glob("*.ttc"))
    print(f"最终字体: {[p.name for p in final]}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
