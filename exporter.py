import os
import re
import time
import zipfile
import platform
import json
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtCore import Qt


def sanitize_tag(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", text.strip())
    return cleaned.strip("_")


def build_contributor_tag(social_id: str, social_name: str = "") -> str:
    # 1.0.2：单填写框时整段放在 social_id，多个用中文逗号隔开
    combined = (social_id or "").strip()
    if social_name and str(social_name).strip():
        combined = f"{combined}，{str(social_name).strip()}" if combined else str(social_name).strip()
    tag = sanitize_tag(combined.replace("，", "_").replace(",", "_"))
    return tag or "contributor"


def save_sample_dual_format(canvas, output_dir: str, char_info: dict, social_id: str, social_name: str = "",
                            img_index: int = 0, color_name: str = "") -> tuple[str, str]:
    os.makedirs(output_dir, exist_ok=True)
    ts = int(time.time() * 1000)
    tag = build_contributor_tag(social_id, social_name)
    color_part = f"_{color_name}" if color_name else ""
    base_name = f"{char_info['hex']}_{char_info['char']}_{tag}_{img_index:02d}{color_part}_{ts}"

    png_path = os.path.join(output_dir, f"{base_name}.png")
    img = QImage(512, 512, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale_x = 512.0 / max(1, canvas.width())
    scale_y = 512.0 / max(1, canvas.height())
    painter.scale(scale_x, scale_y)
    for stroke in canvas.strokes:
        canvas._render_stroke(painter, stroke)
    painter.end()
    img.save(png_path, "PNG")

    svg_path = os.path.join(output_dir, f"{base_name}.svg")
    w, h = canvas.width(), canvas.height()
    contrib = (social_id or "").strip()
    if social_name and str(social_name).strip():
        contrib = f"{contrib}，{str(social_name).strip()}" if contrib else str(social_name).strip()
    svg_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="512" height="512" '
        f'data-char="{char_info["char"]}" data-unicode="{char_info["code"]}" '
        f'data-contributor="{contrib}" data-img-index="{img_index}">',
    ]
    for idx, stroke in enumerate(canvas.strokes):
        if stroke.brush_type == "eraser" or not stroke.points:
            continue
        d_cmds = [f"M {stroke.points[0][0]:.2f} {stroke.points[0][1]:.2f}"]
        for px, py, _ in stroke.points[1:]:
            d_cmds.append(f"L {px:.2f} {py:.2f}")
        pressures = ",".join(f"{p:.2f}" for _, _, p in stroke.points)
        hex_color = stroke.color.name()
        svg_lines.append(
            f'  <path id="stroke_{idx}" d="{" ".join(d_cmds)}" fill="none" stroke="{hex_color}" '
            f'stroke-width="{stroke.base_width:.1f}" stroke-linecap="round" stroke-linejoin="round" '
            f'data-brush="{stroke.brush_type}" data-pressures="{pressures}" />'
        )
    svg_lines.append("</svg>")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write("\n".join(svg_lines))

    return svg_path, png_path


def export_dataset_zip(output_dir: str, zip_path: str, social_id: str, social_name: str = "",
                       version: str = "1.0.0", progress_json: str | None = None) -> int:
    files = [f for f in os.listdir(output_dir) if f.endswith((".svg", ".png"))]
    contrib = (social_id or "").strip()
    if social_name and str(social_name).strip():
        contrib = f"{contrib}，{str(social_name).strip()}" if contrib else str(social_name).strip()
    info_text = (
        f"shytbburmabbur 凉山彝文手写数据集贡献清单 (v{version} · 仅限非商用 · 禁止商用)\n"
        f"贡献者信息: {contrib or '未填写'}\n"
        f"采集端平台: Windows ({platform.platform()})\n"
        f"导出时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"有效样本数(组): {len(files) // 2}\n"
        "请将本 ZIP 压缩包上传至百度网盘，并将分享链接回复至贴吧原帖中，感谢支持！\n"
        "【特别声明】禁止商用！！！本数据仅限非商业学习、研究与交流。\n"
    )
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("contributor_info.txt", info_text)
        for fname in files:
            zf.write(os.path.join(output_dir, fname), arcname=os.path.join("samples", fname))
        if progress_json and os.path.isfile(progress_json):
            zf.write(progress_json, arcname="progress_shyt_v102.json")
    return len(files) // 2


def render_strokes_to_image(strokes, width: int = 512, height: int = 512,
                            src_w: int = 520, src_h: int = 520) -> QImage:
    """Render a list of Stroke objects to a transparent QImage."""
    from canvas_widget import Stroke  # local import to avoid cycles if needed
    img = QImage(width, height, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale_x = width / max(1, src_w)
    scale_y = height / max(1, src_h)
    painter.scale(scale_x, scale_y)
    # Re-use rendering logic by creating a temporary helper
    class _Helper:
        def _render_stroke(self, p, s):
            # Minimal copy of render for offline use
            pts = s.points
            if not pts:
                return
            p.save()
            c = QColor(s.color)
            if s.brush_type == "eraser":
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
                c = QColor(0, 0, 0, 255)
            elif s.brush_type == "highlighter":
                c.setAlphaF(0.32)
            elif s.brush_type == "marker":
                c.setAlphaF(0.68)
            else:
                c.setAlphaF(s.opacity)
            if len(pts) == 1:
                x, y, pr = pts[0]
                r = s.base_width * pr / 2
                p.setBrush(c)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(x - r, y - r, 2 * r, 2 * r)
                p.restore()
                return
            from PyQt6.QtGui import QPen, QPainterPath
            for i in range(len(pts) - 1):
                x0, y0, p0 = pts[i]
                x1, y1, p1 = pts[i + 1]
                mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                mp = (p0 + p1) / 2
                if s.brush_type == "brush":
                    w = s.base_width * (0.3 + mp * 1.6)
                    cap = Qt.PenCapStyle.RoundCap
                elif s.brush_type == "marker":
                    w = s.base_width * 1.4
                    cap = Qt.PenCapStyle.FlatCap
                elif s.brush_type == "ballpoint":
                    w = max(2.0, s.base_width * 0.45)
                    cap = Qt.PenCapStyle.RoundCap
                else:
                    w = s.base_width * (0.6 + mp * 0.8)
                    cap = Qt.PenCapStyle.RoundCap
                pen = QPen(c, w, Qt.PenStyle.SolidLine, cap, Qt.PenJoinStyle.RoundJoin)
                p.setPen(pen)
                path = QPainterPath()
                path.moveTo(x0, y0)
                path.quadTo(x0, y0, mx, my)
                p.drawPath(path)
            p.restore()

    helper = _Helper()
    for st in strokes:
        helper._render_stroke(painter, st)
    painter.end()
    return img



def _stroke_points(stroke) -> list[tuple[float, float]]:
    """Stroke object or dict → list of (x,y)."""
    if stroke is None:
        return []
    if isinstance(stroke, dict):
        pts = stroke.get("points") or []
        out = []
        for p in pts:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                out.append((float(p[0]), float(p[1])))
        return out
    pts = getattr(stroke, "points", None) or []
    out = []
    for p in pts:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            out.append((float(p[0]), float(p[1])))
        else:
            # StrokePoint-like
            out.append((float(p[0]) if not hasattr(p, "x") else float(p.x),
                        float(p[1]) if not hasattr(p, "y") else float(p.y)))
    return out


def _expand_polyline_to_contour(points: list[tuple[float, float]], half_width: float) -> list[tuple[float, float]]:
    """把折线扩成封闭轮廓（左右偏移），供 TrueType 填充。"""
    import math
    if len(points) < 2:
        if len(points) == 1:
            x, y = points[0]
            r = max(half_width, 2.0)
            # 小方块
            return [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)]
        return []
    left, right = [], []
    for i in range(len(points)):
        if i == 0:
            dx = points[1][0] - points[0][0]
            dy = points[1][1] - points[0][1]
        elif i == len(points) - 1:
            dx = points[i][0] - points[i - 1][0]
            dy = points[i][1] - points[i - 1][1]
        else:
            dx = points[i + 1][0] - points[i - 1][0]
            dy = points[i + 1][1] - points[i - 1][1]
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * half_width, dx / length * half_width
        x, y = points[i]
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))
    return left + list(reversed(right))


def export_ttf_from_drawings(drawings: dict, all_chars: list, chosen_indices: dict,
                             output_path: str, font_name: str = "shytbburmabburYiHand") -> tuple[bool, str]:
    """
    用绘画笔画生成 TTF。返回 (成功?, 错误信息)。
    drawings: {hex: [stroke_list 或 dict列表, ...]}
    内置依赖 fontTools（打包时需 collect-all）。
    """
    try:
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
    except ImportError as e:
        return False, f"未找到内置 fontTools，请重新用 build_exe.py 打包。详情: {e}"

    units_per_em = 1000
    # 笔画已是田字格归一化 0~1，或旧像素（from_dict 会处理）；此处按 0~1 映射到 em
    scale = float(units_per_em)
    half_w = 18.0

    glyph_order = [".notdef"]
    char_map = {}
    # glyph_name -> list of contours (each contour = list of (x,y))
    glyph_contours: dict[str, list[list[tuple[float, float]]]] = {}

    for ch_info in all_chars:
        hx = ch_info["hex"]
        imgs = drawings.get(hx) or []
        if not imgs:
            continue
        idx = int(chosen_indices.get(hx, 0) or 0)
        if idx >= len(imgs):
            idx = 0
        strokes = imgs[idx]
        if not strokes:
            continue

        contours = []
        for st in strokes:
            pts = _stroke_points(st)
            if not pts:
                continue
            # 画布坐标 → 字体坐标（Y 轴翻转）
            # 若仍是像素级，粗略归一
            if pts and max(max(abs(a), abs(b)) for a, b in pts) > 1.5:
                pts = [(a / 520.0, b / 520.0) for a, b in pts]
            font_pts = [(x * scale, (1.0 - y) * scale) for x, y in pts]
            # 跳过橡皮
            bt = st.get("brush_type") if isinstance(st, dict) else getattr(st, "brush_type", "pen")
            if bt == "eraser":
                continue
            bw = st.get("base_width") if isinstance(st, dict) else getattr(st, "base_width", 8.0)
            try:
                bw = float(bw)
            except Exception:
                bw = 8.0
            # bw 可能是逻辑宽度(~8-20*scale_factor) 或旧像素
            hw = max(half_w, (bw if bw < 80 else bw * 0.02) * 0.5)
            contour = _expand_polyline_to_contour(font_pts, hw)
            if len(contour) >= 3:
                contours.append(contour)

        if not contours:
            continue

        gname = f"uni{hx}"
        glyph_order.append(gname)
        char_map[ord(ch_info["char"])] = gname
        glyph_contours[gname] = contours

    if len(glyph_order) <= 1:
        return False, "没有可用的笔画数据，无法生成任何字形。"

    try:
        fb = FontBuilder(units_per_em, isTTF=True)
        fb.setupGlyphOrder(glyph_order)
        fb.setupCharacterMap(char_map)

        glyphs = {}
        metrics = {}
        for gname in glyph_order:
            pen = TTGlyphPen(None)
            if gname in glyph_contours:
                for contour in glyph_contours[gname]:
                    if len(contour) < 3:
                        continue
                    pen.moveTo(contour[0])
                    for pt in contour[1:]:
                        pen.lineTo(pt)
                    pen.closePath()
            glyphs[gname] = pen.glyph()
            # advance width, lsb
            metrics[gname] = (units_per_em, 0)

        fb.setupGlyf(glyphs)
        fb.setupHorizontalMetrics(metrics)
        fb.setupHorizontalHeader(ascent=880, descent=-120)
        fb.setupOS2(sTypoAscender=880, sTypoDescender=-120, usWinAscent=880, usWinDescent=120)
        fb.setupPost()
        fb.setupNameTable({
            "familyName": font_name,
            "styleName": "Regular",
            "uniqueFontIdentifier": f"{font_name}:shytbburmabbur:1.0.5",
            "fullName": f"{font_name} Regular",
            "version": "Version 1.0.5",
            "psName": font_name.replace(" ", ""),
            "description": "Handwritten Ancient Yi syllables collected via shytbburmabbur (non-commercial).",
        })
        try:
            fb.setupDummyDSIG()
        except Exception:
            pass
        fb.save(output_path)
        return True, f"已生成 {len(glyph_order) - 1} 个字形 → {output_path}"
    except Exception as e:
        import traceback
        return False, f"字体构建失败: {e}\n{traceback.format_exc()}"



def strokes_similarity(strokes_a: list, strokes_b: list) -> float:
    """
    Very simple similarity score between two stroke lists (0~1).
    Uses total length + bounding box + point count as features.
    Higher = more similar.
    """
    def features(sts):
        total_len = 0.0
        minx = miny = 1e9
        maxx = maxy = -1e9
        npts = 0
        for s in sts:
            pts = s.points if hasattr(s, "points") else s.get("points", [])
            npts += len(pts)
            for i in range(1, len(pts)):
                x0, y0 = pts[i-1][0], pts[i-1][1]
                x1, y1 = pts[i][0], pts[i][1]
                total_len += ((x1-x0)**2 + (y1-y0)**2) ** 0.5
                minx = min(minx, x0, x1)
                maxx = max(maxx, x0, x1)
                miny = min(miny, y0, y1)
                maxy = max(maxy, y0, y1)
        w = max(1, maxx - minx)
        h = max(1, maxy - miny)
        return total_len, w, h, npts

    if not strokes_a or not strokes_b:
        return 0.0
    fa = features(strokes_a)
    fb = features(strokes_b)
    # Relative differences
    scores = []
    for a, b in zip(fa, fb):
        if a + b == 0:
            scores.append(1.0)
        else:
            scores.append(1.0 - abs(a - b) / (a + b + 1e-6))
    return sum(scores) / len(scores)
