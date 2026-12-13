"""
田字格画布 v1.0.6
- 笔画统一存为「相对田字格」归一化坐标 (0~1)，避免窗口缩放后位移/变形
- 虚影与笔画共用同一套田字格矩形，关系固定可序列化
"""
import math
import random
from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QPointF, QRectF, QEvent, pyqtSignal
from PyQt6.QtGui import (
    QPainter, QPen, QColor, QPainterPath, QFont, QImage, QBrush, QTabletEvent
)

# 逻辑分辨率：存盘与识别一律相对此坐标系的比例
LOGICAL_SIDE = 1000.0

def load_yi_display_font(pixel_size: int) -> QFont:
    """优先使用 fonts/ 目录中的字体（古彝文双字体取第一个可加载的）。"""
    import os, sys
    candidates = []
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for d in (os.path.join(base, "fonts"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")):
        if os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                if name.lower().endswith((".ttf", ".otf", ".ttc")):
                    candidates.append(os.path.join(d, name))
    from PyQt6.QtGui import QFontDatabase
    for path in candidates:
        try:
            fid = QFontDatabase.addApplicationFont(path)
            if fid >= 0:
                families = QFontDatabase.applicationFontFamilies(fid)
                if families:
                    f = QFont(families[0])
                    f.setPixelSize(pixel_size)
                    return f
        except Exception:
            continue
    f = QFont("Microsoft Yi Baiti")
    f.setPixelSize(pixel_size)
    return f



class Stroke:
    def __init__(self, brush_type: str, color: QColor, base_width: float, opacity: float):
        self.brush_type = brush_type
        self.color = color
        # base_width 存「相对 LOGICAL_SIDE 的比例宽度」* LOGICAL_SIDE，便于缩放
        self.base_width = base_width
        self.opacity = opacity
        # points: (nx, ny, pressure) 归一化到田字格 0~1
        self.points = []

    def to_dict(self) -> dict:
        return {
            "brush_type": self.brush_type,
            "color": self.color.name(QColor.NameFormat.HexArgb),
            "base_width": self.base_width,
            "opacity": self.opacity,
            "coord_space": "grid_norm_v1",  # 标记新格式
            "points": [[round(x, 5), round(y, 5), round(p, 3)] for x, y, p in self.points],
        }

    @staticmethod
    def from_dict(d: dict, layout_meta: dict | None = None) -> "Stroke":
        if not isinstance(d, dict):
            return Stroke("pen", QColor("#111111"), 8.0, 1.0)
        s = Stroke(
            d.get("brush_type", "pen"),
            QColor(d.get("color", "#FF111111")),
            float(d.get("base_width", 8.0)),
            float(d.get("opacity", 1.0)),
        )
        raw = d.get("points") or []
        pts = []
        for p in raw:
            try:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    pts.append((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.6))
            except (TypeError, ValueError):
                continue
        space = d.get("coord_space", "")
        # 已是归一化
        if space == "grid_norm_v1":
            s.points = pts
            return s
        if not pts:
            s.points = []
            return s
        max_v = max(max(abs(x), abs(y)) for x, y, _ in pts)
        if max_v <= 1.5:
            # 已在 0~1 范围
            s.points = pts
            return s
        # —— 旧版像素坐标 → 田字格归一化 ——
        meta = layout_meta or {}
        gw = float(meta.get("grid_side") or 0)
        gx = float(meta.get("grid_x") or 0)
        gy = float(meta.get("grid_y") or 0)
        ww = float(meta.get("widget_w") or 0)
        wh = float(meta.get("widget_h") or 0)
        if gw > 10:
            # 有保存时的田字格几何，精确还原
            pts = [
                (max(0.0, min(1.0, (x - gx) / gw)),
                 max(0.0, min(1.0, (y - gy) / gw)),
                 pr)
                for x, y, pr in pts
            ]
            s.base_width = float(d.get("base_width", 8.0)) * (LOGICAL_SIDE / gw)
        elif ww > 10 and wh > 10:
            margin = min(ww, wh) * float(meta.get("margin_ratio", 16.0 / 520.0))
            side = min(ww, wh) - 2 * margin
            ox = (ww - side) / 2.0
            oy = (wh - side) / 2.0
            pts = [
                (max(0.0, min(1.0, (x - ox) / side)),
                 max(0.0, min(1.0, (y - oy) / side)),
                 pr)
                for x, y, pr in pts
            ]
            s.base_width = float(d.get("base_width", 8.0)) * (LOGICAL_SIDE / max(side, 1))
        else:
            # 无元数据：用笔画包围盒映射到田字格内 0.12~0.88，避免飞出
            xs = [x for x, y, _ in pts]
            ys = [y for x, y, _ in pts]
            minx, maxx = min(xs), max(xs)
            miny, maxy = min(ys), max(ys)
            bw = max(maxx - minx, 1.0)
            bh = max(maxy - miny, 1.0)
            # 保持纵横比，居中放入 0.12~0.88
            box = 0.76
            scale = box / max(bw, bh)
            cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
            pts = [
                (0.5 + (x - cx) * scale, 0.5 + (y - cy) * scale, pr)
                for x, y, pr in pts
            ]
            s.base_width = float(d.get("base_width", 8.0)) * (LOGICAL_SIDE / max(bw, bh)) * box
        s.points = pts
        return s


class YiCanvasWidget(QWidget):
    swipe_detected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(400, 400)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.target_char = "ꀀ"
        self.target_font_file = None  # basename of preferred font
        self.show_ghost = True
        self.ghost_opacity = 0.22
        self.trace_mode = True

        self.brush_type = "pen"
        self.brush_color = QColor("#111111")
        self.base_width = 8.0  # UI 滑条值，逻辑像素相对 1000 侧
        self.brush_opacity = 1.0

        self.strokes: list[Stroke] = []
        self.redo_stack: list[Stroke] = []
        self.current_stroke: Stroke | None = None
        self.tablet_active = False

        self._press_pos: QPointF | None = None
        self._drawing = False
        self._swipe_threshold = 80
        self.delete_mode = False
        self.selected_stroke_indices: list[int] = []
        self._clipboard_stroke = None  # Stroke dict


        # 布局元数据：与笔画一起可写入文件，保证虚影/格/笔位置一致
        self.layout_meta = {
            "version": 1,
            "logical_side": LOGICAL_SIDE,
            "margin_ratio": 16.0 / 520.0,  # 相对控件短边的边距比例（与历史一致）
        }

    def get_layout_meta(self) -> dict:
        box = self._get_grid_rect()
        return {
            **self.layout_meta,
            "widget_w": self.width(),
            "widget_h": self.height(),
            "grid_x": box.x(),
            "grid_y": box.y(),
            "grid_side": box.width(),
        }

    def set_character(self, char: str, keep_strokes: bool = False, font_file: str | None = None):
        self.target_char = char
        if font_file is not None:
            self.target_font_file = font_file
        if not keep_strokes:
            self.clear_canvas()
        self.update()

    def clear_canvas(self):
        self.strokes.clear()
        self.redo_stack.clear()
        self.current_stroke = None
        self.update()

    def load_strokes(self, stroke_dicts: list, layout_meta: dict | None = None):
        self.strokes = []
        self.redo_stack.clear()
        self.current_stroke = None
        meta = layout_meta or self.layout_meta
        if not stroke_dicts:
            self.update()
            return
        for d in stroke_dicts:
            try:
                if isinstance(d, dict):
                    st = Stroke.from_dict(d, layout_meta=meta)
                elif isinstance(d, Stroke):
                    st = d
                else:
                    continue
                if st.points:
                    self.strokes.append(st)
            except Exception:
                continue
        self.update()

    def get_strokes_data(self) -> list[dict]:
        """始终输出归一化坐标 + layout 元信息挂在每条可选；主存仍为 list of stroke dict。"""
        return [s.to_dict() for s in self.strokes]

    def has_content(self) -> bool:
        return any(len(s.points) > 0 for s in self.strokes)

    def undo(self):
        if self.strokes:
            self.redo_stack.append(self.strokes.pop())
            self.update()

    def redo(self):
        if self.redo_stack:
            self.strokes.append(self.redo_stack.pop())
            self.update()

    def _get_grid_rect(self) -> QRectF:
        """田字格：保持正方形，居中，边距与短边成比例（不随长边拉扁）。"""
        margin = min(self.width(), self.height()) * self.layout_meta.get("margin_ratio", 0.03)
        margin = max(8.0, margin)
        side = min(self.width(), self.height()) - 2 * margin
        x = (self.width() - side) / 2.0
        y = (self.height() - side) / 2.0
        return QRectF(x, y, side, side)

    def _widget_to_norm(self, pos: QPointF) -> tuple[float, float]:
        box = self._get_grid_rect()
        if box.width() <= 1:
            return 0.5, 0.5
        nx = (pos.x() - box.x()) / box.width()
        ny = (pos.y() - box.y()) / box.height()
        return nx, ny

    def _norm_to_widget(self, nx: float, ny: float) -> QPointF:
        box = self._get_grid_rect()
        return QPointF(box.x() + nx * box.width(), box.y() + ny * box.height())

    def _ui_width_to_logical(self, w: float) -> float:
        box = self._get_grid_rect()
        if box.width() <= 1:
            return w
        return w * (LOGICAL_SIDE / box.width())

    def _logical_width_to_ui(self, lw: float) -> float:
        box = self._get_grid_rect()
        return lw * (box.width() / LOGICAL_SIDE)

    def tabletEvent(self, event: QTabletEvent):
        pos = event.position()
        pressure = max(0.1, event.pressure())
        if event.type() == QEvent.Type.TabletPress:
            self.tablet_active = True
            self._drawing = True
            self._start_stroke(pos, pressure)
        elif event.type() == QEvent.Type.TabletMove and self.current_stroke:
            self._append_point(pos, pressure)
        elif event.type() == QEvent.Type.TabletRelease:
            self._end_stroke()
            self.tablet_active = False
            self._drawing = False
        event.accept()

    def mousePressEvent(self, event):
        if self.tablet_active:
            return
        if event.button() == Qt.MouseButton.RightButton:
            idx = self.hit_test_stroke(event.position())
            if idx >= 0:
                self.selected_stroke_indices = [idx]
                self.update()
                from PyQt6.QtWidgets import QMenu
                menu = QMenu(self)
                act_del = menu.addAction("删除此笔画")
                act_copy = menu.addAction("复制此笔画")
                act_paste = menu.addAction("粘贴笔画")
                chosen = menu.exec(event.globalPosition().toPoint())
                if chosen == act_del:
                    self.delete_selected_strokes()
                elif chosen == act_copy:
                    self.copy_selected_stroke()
                elif chosen == act_paste:
                    self.paste_stroke()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.delete_mode:
            idx = self.hit_test_stroke(event.position())
            if idx >= 0:
                if idx in self.selected_stroke_indices:
                    self.selected_stroke_indices.remove(idx)
                else:
                    self.selected_stroke_indices.append(idx)
                self.update()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position()
            self._drawing = False
            self._start_stroke(event.position(), 0.6)

    def mouseMoveEvent(self, event):
        if self.tablet_active:
            return
        if self.current_stroke and (event.buttons() & Qt.MouseButton.LeftButton):
            nx, ny = self._widget_to_norm(event.position())
            if self.current_stroke.points:
                last = self.current_stroke.points[-1]
                dist = math.hypot(nx - last[0], ny - last[1]) * self._get_grid_rect().width()
            else:
                dist = 10
            if dist >= 1.5:
                self._drawing = True
            sim_pressure = max(0.35, min(0.95, 1.0 - dist / 45.0))
            self._append_point(event.position(), sim_pressure)

    def mouseReleaseEvent(self, event):
        if self.tablet_active:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._end_stroke()
            if self._press_pos is not None and not self._drawing:
                dx = event.position().x() - self._press_pos.x()
                dy = event.position().y() - self._press_pos.y()
                dist = math.hypot(dx, dy)
                if dist >= self._swipe_threshold:
                    if abs(dx) > abs(dy):
                        self.swipe_detected.emit("left" if dx < 0 else "right")
                    else:
                        self.swipe_detected.emit("up" if dy < 0 else "down")
            self._press_pos = None
            self._drawing = False

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if abs(delta) > 20:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.swipe_detected.emit("left" if delta > 0 else "right")
            else:
                self.swipe_detected.emit("up" if delta > 0 else "down")
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # 归一化坐标不依赖像素，仅重绘即可对齐虚影
        self.update()

    def _start_stroke(self, pos: QPointF, pressure: float):
        self.redo_stack.clear()
        # 把 UI 宽度换算成逻辑宽度存盘
        logical_w = self._ui_width_to_logical(self.base_width)
        self.current_stroke = Stroke(
            self.brush_type, QColor(self.brush_color), logical_w, self.brush_opacity
        )
        nx, ny = self._widget_to_norm(pos)
        self.current_stroke.points.append((nx, ny, pressure))
        self.update()

    def _append_point(self, pos: QPointF, pressure: float):
        if not self.current_stroke:
            return
        nx, ny = self._widget_to_norm(pos)
        lx, ly, _ = self.current_stroke.points[-1]
        # 归一化距离阈值
        if math.hypot(nx - lx, ny - ly) * self._get_grid_rect().width() >= 1.5:
            self.current_stroke.points.append((nx, ny, pressure))
            self.update()

    def _end_stroke(self):
        if self.current_stroke and len(self.current_stroke.points) > 0:
            self.strokes.append(self.current_stroke)
        self.current_stroke = None
        self.update()


    def set_delete_mode(self, on: bool):
        self.delete_mode = on
        if not on:
            self.selected_stroke_indices.clear()
        self.update()

    def hit_test_stroke(self, pos: QPointF) -> int:
        """Return stroke index under pos (widget coords), or -1."""
        box = self._get_grid_rect()
        px, py = pos.x(), pos.y()
        best_i, best_d = -1, 12.0  # pixel threshold
        for i, st in enumerate(self.strokes):
            for nx, ny, _ in st.points:
                wp = self._norm_to_widget(nx, ny)
                d = ((wp.x() - px) ** 2 + (wp.y() - py) ** 2) ** 0.5
                if d < best_d:
                    best_d = d
                    best_i = i
        return best_i

    def delete_selected_strokes(self):
        if not self.selected_stroke_indices:
            return
        for i in sorted(self.selected_stroke_indices, reverse=True):
            if 0 <= i < len(self.strokes):
                self.redo_stack.append(self.strokes.pop(i))
        self.selected_stroke_indices.clear()
        self.update()

    def copy_selected_stroke(self):
        if not self.selected_stroke_indices:
            return
        i = self.selected_stroke_indices[0]
        if 0 <= i < len(self.strokes):
            self._clipboard_stroke = self.strokes[i].to_dict()

    def paste_stroke(self):
        if not self._clipboard_stroke:
            return
        from copy import deepcopy
        self.strokes.append(Stroke.from_dict(deepcopy(self._clipboard_stroke)))
        self.update()

    def scale_all_stroke_widths(self, factor: float):
        """Multiply all strokes' logical base_width by factor (e.g. 1.05 / 0.95)."""
        if abs(factor - 1.0) < 1e-6:
            return
        for st in self.strokes:
            st.base_width = max(0.5, st.base_width * factor)
        if self.current_stroke:
            self.current_stroke.base_width = max(0.5, self.current_stroke.base_width * factor)
        self.update()

    def set_all_stroke_widths_logical(self, logical_w: float):
        logical_w = max(0.5, float(logical_w))
        for st in self.strokes:
            st.base_width = logical_w
        self.base_width = logical_w * (self._get_grid_rect().width() / LOGICAL_SIDE) if self._get_grid_rect().width() > 1 else logical_w
        self.update()


    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#FFFFFF"))

        box = self._get_grid_rect()
        self._draw_tian_zi_ge(painter, box)
        if self.show_ghost and self.target_char:
            self._draw_ghost_char(painter, box)

        ink_layer = QImage(self.size(), QImage.Format.Format_ARGB32_Premultiplied)
        ink_layer.fill(Qt.GlobalColor.transparent)
        ink_painter = QPainter(ink_layer)
        ink_painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for i, stroke in enumerate(self.strokes):
            self._render_stroke(ink_painter, stroke)
            if i in self.selected_stroke_indices:
                # selection halo
                ink_painter.save()
                ink_painter.setPen(QPen(QColor("#1890FF"), 2, Qt.PenStyle.DashLine))
                for nx, ny, _ in stroke.points[:: max(1, len(stroke.points)//20) ]:
                    wp = self._norm_to_widget(nx, ny)
                    ink_painter.drawEllipse(wp, 4, 4)
                ink_painter.restore()
        if self.current_stroke:
            self._render_stroke(ink_painter, self.current_stroke)

        ink_painter.end()
        painter.drawImage(0, 0, ink_layer)

    def _draw_tian_zi_ge(self, painter: QPainter, box: QRectF):
        painter.setPen(QPen(QColor("#D9534F"), 2.5))
        painter.drawRect(box)
        dash_pen = QPen(QColor("#E6A19E"), 1.2, Qt.PenStyle.DashLine)
        painter.setPen(dash_pen)
        cx, cy = box.center().x(), box.center().y()
        painter.drawLine(QPointF(cx, box.top()), QPointF(cx, box.bottom()))
        painter.drawLine(QPointF(box.left(), cy), QPointF(box.right(), cy))
        painter.drawLine(box.topLeft(), box.bottomRight())
        painter.drawLine(box.topRight(), box.bottomLeft())

    def _draw_ghost_char(self, painter: QPainter, box: QRectF):
        painter.save()
        color = QColor("#666666")
        color.setAlphaF(self.ghost_opacity if self.trace_mode else 0.75)
        painter.setPen(color)
        try:
            from font_loader import font_for_char
            if self.trace_mode:
                font = font_for_char(self.target_char, int(box.height() * 0.78), self.target_font_file)
            else:
                font = font_for_char(self.target_char, int(box.height() * 0.18), self.target_font_file)
        except Exception:
            font = QFont("Segoe UI Symbol")
            font.setPixelSize(int(box.height() * (0.78 if self.trace_mode else 0.18)))
        painter.setFont(font)
        if self.trace_mode:
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.target_char)
        else:
            ref_rect = QRectF(box.left() + 10, box.top() + 10, box.width() * 0.25, box.height() * 0.25)
            painter.drawText(ref_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self.target_char)
        painter.restore()

    def _render_stroke(self, painter: QPainter, stroke: Stroke):
        pts = stroke.points
        if not pts:
            return
        painter.save()
        c = QColor(stroke.color)
        if stroke.brush_type == "eraser":
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            c = QColor(0, 0, 0, 255)
        elif stroke.brush_type == "highlighter":
            c.setAlphaF(0.32)
        elif stroke.brush_type == "marker":
            c.setAlphaF(0.68)
        else:
            c.setAlphaF(stroke.opacity)

        # 逻辑宽度 → 当前像素宽度
        ui_base = self._logical_width_to_ui(stroke.base_width)

        def to_xy(i):
            return self._norm_to_widget(pts[i][0], pts[i][1])

        if len(pts) == 1:
            pt = to_xy(0)
            p = pts[0][2]
            r = ui_base * p / 2
            painter.setBrush(QBrush(c))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(pt, r, r)
            painter.restore()
            return

        for i in range(len(pts) - 1):
            p0 = to_xy(i)
            p1 = to_xy(i + 1)
            mp = (pts[i][2] + pts[i + 1][2]) / 2
            mx = (p0.x() + p1.x()) / 2
            my = (p0.y() + p1.y()) / 2

            if stroke.brush_type == "brush":
                w = ui_base * (0.3 + mp * 1.6)
                cap = Qt.PenCapStyle.RoundCap
            elif stroke.brush_type == "marker":
                w = ui_base * 1.4
                cap = Qt.PenCapStyle.FlatCap
            elif stroke.brush_type == "ballpoint":
                w = max(2.0, ui_base * 0.45)
                cap = Qt.PenCapStyle.RoundCap
            elif stroke.brush_type == "pencil":
                w = max(2.5, ui_base * (0.5 + mp * 0.5))
                cap = Qt.PenCapStyle.RoundCap
                rng = random.Random(int(p0.x() * 31 + p0.y() * 17))
                for _ in range(3):
                    ox, oy = rng.uniform(-w * 0.4, w * 0.4), rng.uniform(-w * 0.4, w * 0.4)
                    painter.setPen(QPen(c, 1.2))
                    painter.drawPoint(QPointF(mx + ox, my + oy))
            else:
                w = ui_base * (0.6 + mp * 0.8)
                cap = Qt.PenCapStyle.RoundCap

            pen = QPen(c, w, Qt.PenStyle.SolidLine, cap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            path = QPainterPath(p0)
            path.quadTo(QPointF(mx, my), p1)
            painter.drawPath(path)

        painter.restore()
