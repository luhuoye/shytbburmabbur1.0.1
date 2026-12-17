import sys
import os
import json
import time
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QListWidget,
    QListWidgetItem, QLineEdit, QPushButton, QLabel, QComboBox, QSlider,
    QCheckBox, QFileDialog, QMessageBox, QColorDialog, QGroupBox, QDialog,
    QSpinBox, QProgressBar, QInputDialog, QTextEdit, QPlainTextEdit, QTabWidget
)
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QFont, QIcon, QDesktopServices, QColor, QBrush
from yi_chars import get_all_yi_characters
from font_loader import font_for_char, register_all_fonts, ui_font
from canvas_widget import YiCanvasWidget, Stroke
from ime_engine import ImeEngine, is_yi_char
from yi_ime_panel import HandwriteYiImePanel
from sample_levels import level_for_count, filter_label, global_min_level_name
from exporter import (
    save_sample_dual_format, export_dataset_zip, build_contributor_tag,
    export_ttf_from_drawings, strokes_similarity
)

APP_VERSION = "1.0.2"
MIN_CHARS_FOR_EXPORT = 5
APP_LANGUAGE = "中文（简体）"
APP_PRODUCT_NAME = "shytbburmabbur"
APP_COPYRIGHT = "泸沽实验三班"
APP_DESCRIPTION = "古彝文手写图收集软件"
APP_PURPOSE = (
    "本软件用于采集凉山古彝文（Unicode 彝文区）手写样本，"
    "支持多图、多组、描红临摹、笔刷压感与进度保存，"
    "导出 PNG/SVG 及 ZIP 数据集，供非商业学习与研究使用。"
)
APP_TUTORIAL = (
    "【使用教程】\n"
    "1. 左侧列表选择彝文字，或搜索拼音/Unicode；双击跳转。\n"
    "2. 中间画布书写：上下滑/滚轮换字，左右滑换同字多图。\n"
    "3. 同一字可「＋新建本字图」多张；支持撤销/重做/清空。\n"
    "4. 右侧调节笔刷、粗细、颜色、描红虚影。\n"
    "5. 点击「关于软件」填写贡献者信息（多个用中文逗号，隔开），\n"
    "   并可导出图片或 ZIP；保存进度/导出前必须填写贡献者。\n"
    "6. 至少完成 5 个不同字才可导出 ZIP。\n"
    "7. 展示用字体放入 fonts/ 文件夹后重启。\n"
    "\n"
    "【特别声明】禁止商用！！！本软件及导出数据仅限非商业学习、研究与交流，严禁任何商业用途。"
)


def resource_path(rel_path: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


class FontSelectDialog(QDialog):
    """Dialog to choose which image of each character will be used for TTF/OTF export."""

    def __init__(self, parent, all_chars, drawings, chosen_indices):
        super().__init__(parent)
        self.setWindowTitle(f"shytbburmabbur v{APP_VERSION} - 古彝文手写图收集软件 (仅限非商用 · 禁止商用)")
        self.resize(700, 780)
        self.all_chars = all_chars
        self.drawings = drawings
        self.chosen = dict(chosen_indices)  # hex -> idx
        self.current_row = 0
        self._build_ui()
        self._load_current()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        self.header = QLabel()
        self.header.setFont(QFont("Microsoft YaHei", 14, QFont.Weight.Bold))
        self.header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.header)

        self.canvas = YiCanvasWidget()
        self.canvas.show_ghost = True
        self.canvas.trace_mode = True
        self.canvas.setEnabled(False)  # view only
        layout.addWidget(self.canvas, 1)

        nav = QHBoxLayout()
        btn_prev_char = QPushButton("↑ 上一字")
        btn_next_char = QPushButton("↓ 下一字")
        btn_prev_img = QPushButton("← 上一图")
        btn_next_img = QPushButton("→ 下一图")
        btn_prev_char.clicked.connect(lambda: self._change_char(-1))
        btn_next_char.clicked.connect(lambda: self._change_char(1))
        btn_prev_img.clicked.connect(lambda: self._change_img(-1))
        btn_next_img.clicked.connect(lambda: self._change_img(1))
        nav.addWidget(btn_prev_char)
        nav.addWidget(btn_next_char)
        nav.addWidget(btn_prev_img)
        nav.addWidget(btn_next_img)
        layout.addLayout(nav)

        self.canvas.swipe_detected.connect(self._on_swipe)

        btn_row = QHBoxLayout()
        btn_ok = QPushButton("确认选择并关闭")
        btn_ok.setStyleSheet("background:#2E7D32;color:white;font-weight:bold;padding:10px;")
        btn_ok.clicked.connect(self.accept)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_ok)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

    def _on_swipe(self, direction: str):
        if direction == "up":
            self._change_char(-1)
        elif direction == "down":
            self._change_char(1)
        elif direction == "left":
            self._change_img(-1)
        elif direction == "right":
            self._change_img(1)

    def _change_char(self, delta: int):
        self.current_row = max(0, min(len(self.all_chars) - 1, self.current_row + delta))
        self._load_current()

    def _change_img(self, delta: int):
        ch = self.all_chars[self.current_row]
        hx = ch["hex"]
        imgs = self.drawings.get(hx, [])
        if not imgs:
            return
        cur = self.chosen.get(hx, 0)
        new_idx = max(0, min(len(imgs) - 1, cur + delta))
        self.chosen[hx] = new_idx
        self._load_current()

    def _load_current(self):
        ch = self.all_chars[self.current_row]
        hx = ch["hex"]
        imgs = self.drawings.get(hx, [])
        idx = self.chosen.get(hx, 0)
        if imgs:
            idx = max(0, min(len(imgs) - 1, idx))
            self.chosen[hx] = idx
            self.canvas.set_character(ch["char"], keep_strokes=True, font_file=ch.get("source_font"))
            self.canvas.load_strokes(imgs[idx], layout_meta=getattr(self, 'saved_layout_meta', None))
        else:
            self.canvas.set_character(ch["char"], font_file=ch.get("source_font"))
            self.canvas.clear_canvas()
        total_done = sum(1 for h, lst in self.drawings.items() if lst)
        self.header.setText(
            f"{ch['char']}  {ch['code']}  ·  图 {idx+1}/{max(1,len(imgs))}  "
            f"(已有绘画 {total_done}/{len(getattr(parent, 'all_chars', []) or [])})"
        )



class ImePracticeDialog(QDialog):
    """古彝文手写输入法 / 练习：跟读资料、自由书写、识别与补画建议。"""

    def __init__(self, parent, drawings: dict, engine: "ImeEngine"):
        super().__init__(parent)
        self.setWindowTitle(f"古彝文手写输入法 · 练习 (v{APP_VERSION})")
        self.resize(900, 820)
        self.drawings = drawings
        self.engine = engine
        self._total_chars = len(getattr(parent, 'all_chars', []) or [])
        self.segments: list[list] = []  # committed char strokes
        self._build()
        self._new_prompt()

    def _build(self):
        layout = QVBoxLayout(self)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.prompt_label = QLabel()
        self.prompt_label.setFont(QFont("Microsoft Yi Baiti", 28))
        self.prompt_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prompt_label.setStyleSheet("background:#FFF8E1;padding:12px;border:1px solid #FFCC80;")
        layout.addWidget(self.prompt_label)

        self.canvas = YiCanvasWidget()
        self.canvas.show_ghost = False
        layout.addWidget(self.canvas, 1)

        row = QHBoxLayout()
        b_commit = QPushButton("确认本字 →")
        b_commit.setStyleSheet("background:#2E7D32;color:white;font-weight:bold;padding:8px;")
        b_commit.clicked.connect(self._commit_char)
        b_clear = QPushButton("清空本字")
        b_clear.clicked.connect(self.canvas.clear_canvas)
        b_undo = QPushButton("撤销笔画")
        b_undo.clicked.connect(self.canvas.undo)
        b_recog = QPushButton("识别整句")
        b_recog.setStyleSheet("background:#1565C0;color:white;font-weight:bold;padding:8px;")
        b_recog.clicked.connect(self._recognize)
        b_free = QPushButton("自由书写(无提示)")
        b_free.clicked.connect(self._free_mode)
        b_next = QPushButton("换一条资料")
        b_next.clicked.connect(self._new_prompt)
        for w in (b_undo, b_clear, b_commit, b_recog, b_free, b_next):
            row.addWidget(w)
        layout.addLayout(row)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("识别结果与补画建议将显示在这里…")
        self.output.setMaximumHeight(140)
        layout.addWidget(self.output)

        bottom = QHBoxLayout()
        b_import = QPushButton("导入彝文 TXT 资料")
        b_import.clicked.connect(self._import_txt)
        b_builtin = QPushButton("恢复内置随机词句")
        b_builtin.clicked.connect(self._reset_corpus)
        b_close = QPushButton("关闭")
        b_close.clicked.connect(self.accept)
        bottom.addWidget(b_import)
        bottom.addWidget(b_builtin)
        bottom.addStretch()
        bottom.addWidget(b_close)
        layout.addLayout(bottom)
        self._refresh_status()

    def _refresh_status(self):
        done = self.engine.count_complete_chars(self.drawings)
        src = self.engine.imported_path or "内置随机组合（无实际语意）"
        self.status.setText(
            f"字库完成度: {done}/{getattr(self, '_total_chars', done)}　·　资料来源: {src}　·　"
            f"已写入本句 {len(self.segments)} 字　·　手写数据直接来自绘画样本"
        )

    def _new_prompt(self):
        self.segments.clear()
        self.current_prompt = self.engine.random_prompt()
        self.prompt_label.setText(self.current_prompt)
        self.canvas.clear_canvas()
        cov = self.engine.analyze_prompt_coverage(self.current_prompt, self.drawings)
        tip = ""
        if cov["missing"]:
            tip = "　⚠ 本句含未绘画字: " + " ".join(cov["missing"][:8])
        self.output.setPlainText("请按提示逐字书写，每写完一字点「确认本字」。" + tip)
        self._refresh_status()

    def _free_mode(self):
        self.segments.clear()
        self.current_prompt = ""
        self.prompt_label.setText("（自由书写模式 — 无提示）")
        self.canvas.clear_canvas()
        self.output.setPlainText("自由书写：可写任意字，点「确认本字」分段，再「识别整句」。")
        self._refresh_status()

    def _commit_char(self):
        data = self.canvas.get_strokes_data()
        if not data:
            QMessageBox.information(self, "提示", "请先书写再确认本字。")
            return
        strokes = [Stroke.from_dict(d) for d in data]
        self.segments.append(strokes)
        self.canvas.clear_canvas()
        self._refresh_status()
        # 若有提示且已写满长度，自动识别
        if self.current_prompt and len(self.segments) >= len(self.current_prompt):
            self._recognize()

    def _recognize(self):
        if not self.segments and self.canvas.has_content():
            self.segments.append([Stroke.from_dict(d) for d in self.canvas.get_strokes_data()])
        if not self.segments:
            QMessageBox.information(self, "提示", "没有可识别的笔画。")
            return
        expected = self.current_prompt or None
        text, suggestions = self.engine.recognize_sequence(self.segments, self.drawings, expected)
        lines = [
            f"识别结果: {text}",
            f"期望提示: {self.current_prompt or '（自由书写）'}",
        ]
        if expected and text == expected:
            lines.append("✓ 与提示完全一致。")
        elif expected:
            lines.append("与提示不完全一致，可对照补画弱样本字。")
        if suggestions:
            lines.append("建议增加绘画的彝文字（样本少或匹配弱）:")
            lines.append(" ".join(suggestions))
        else:
            lines.append("当前样本覆盖较好。")
        self.output.setPlainText("\n".join(lines))

    def _import_txt(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入彝文 TXT", "", "Text (*.txt);;All (*.*)")
        if not path:
            return
        n = self.engine.import_txt(path)
        if n == 0:
            QMessageBox.warning(self, "导入失败", "文件中未检测到古古彝文（U+A000–U+A48C）。")
        else:
            QMessageBox.information(self, "导入成功", f"已载入 {n} 条练习资料。")
            self._new_prompt()

    def _reset_corpus(self):
        self.engine.reset_builtin_corpus()
        self._new_prompt()
        QMessageBox.information(self, "已恢复", "已使用内置随机词句资料库。")



class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"shytbburmabbur v{APP_VERSION} - 古彝文手写图收集软件 (仅限非商用 · 禁止商用)")
        self.resize(1200, 780)

        icon_file = resource_path(os.path.join("assets", "app_icon.png"))
        if os.path.exists(icon_file):
            self.setWindowIcon(QIcon(icon_file))

        self.data_dir = os.path.join(os.path.expanduser("~"), "shytbburmabbur_HandwriteData")
        os.makedirs(self.data_dir, exist_ok=True)
        self.config_path = os.path.join(self.data_dir, "user_profile.json")
        self.progress_path = os.path.join(self.data_dir, "progress_shyt_v102.json")
        self.contributor_text = ""  # 单个填写框：多个名称/ID 用中文逗号，隔开

        register_all_fonts()
        self.all_chars = get_all_yi_characters()
        self.total_chars = len(self.all_chars)
        if self.total_chars == 0:
            # 无字体时占位，避免崩溃；启动后提示
            self.all_chars = [{"char": "?", "hex": "0000", "code": "U+0000", "pinyin": "", "source_font": ""}]
            self.total_chars = 0

        self.current_char_data = self.all_chars[0]
        self.current_char_idx = 0

        # drawings[hex] = list of stroke_dicts lists
        self.drawings: dict[str, list[list[dict]]] = {}
        # current image index per hex
        self.img_indices: dict[str, int] = {}
        # which image chosen for font
        self.font_chosen: dict[str, int] = {}
        self.ime_engine = ImeEngine()
        self.filter_key = "all"  # all | zero|red|orange|green|blue|purple
        self.filtered_indices: list[int] = list(range(max(1, len(self.all_chars))))  # indices into all_chars
        self.filter_pos = 0
        self.saved_layout_meta = {}
        self.current_group = 0
        # groups: list of {drawings, img_indices}
        self.groups: list[dict] = [{"drawings": {}, "img_indices": {}}]

        self.setFont(ui_font(13))
        self._init_ui()
        self._load_default_profile()
        self._load_progress()
        self._load_char_list(self.all_chars)
        self._load_current_image()
        self._refresh_ui_state()
        self._update_stats_labels()
        if self.total_chars == 0:
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(300, lambda: QMessageBox.warning(
                self, "未找到古彝文字体",
                "fonts/ 中没有可用的 .ttf/.otf。\n"
                "请将 engenu.zip.00/.01/.02 放入 fonts/ 后运行\n"
                "python scripts/prepare_fonts.py 再启动。\n"
                "与 bburmabbur（古彝文软件）相互独立。"
            ))

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(6)

        # ---- Top title bar: 软件名称 + 关于软件 ----
        title_bar = QHBoxLayout()
        self.title_label = QLabel(f"{APP_PRODUCT_NAME} v{APP_VERSION} · {APP_DESCRIPTION}")
        self.title_label.setFont(QFont("Microsoft YaHei", 13, QFont.Weight.Bold))
        self.title_label.setStyleSheet("color:#1A237E;")
        title_bar.addWidget(self.title_label)
        title_bar.addStretch()
        btn_about = QPushButton("关于软件")
        btn_about.setStyleSheet(
            "background:#3949AB;color:white;font-weight:bold;padding:6px 14px;border-radius:4px;"
        )
        btn_about.clicked.connect(self._show_about_dialog)
        title_bar.addWidget(btn_about)
        root_layout.addLayout(title_bar)

        main_layout = QHBoxLayout()
        root_layout.addLayout(main_layout, 1)

        # ---- Left panel ----
        left_panel = QVBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索彝文 / 拼音 / Unicode(如 A071)...")
        self.search_input.textChanged.connect(self._on_search)
        left_panel.addWidget(self.search_input)

        # 颜色分类统计栏
        self.stats_bar = QHBoxLayout()
        self.stat_buttons: dict[str, QPushButton] = {}
        for key, text in [
            ("all", "全部"),
            ("zero", "⚫0份"),
            ("red", "🔴1-9"),
            ("orange", "🟡10-29"),
            ("green", "🟢30-49"),
            ("blue", "🔵50-99"),
            ("purple", "🟣≥100"),
        ]:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setStyleSheet("padding:2px 4px;font-size:11px;")
            btn.clicked.connect(lambda checked, k=key: self._set_filter(k))
            self.stat_buttons[key] = btn
            self.stats_bar.addWidget(btn)
        left_panel.addLayout(self.stats_bar)
        self.stat_buttons["all"].setChecked(True)

        # 筛选后上下跳转
        self.nav_filter_row = QHBoxLayout()
        self.btn_filt_prev = QPushButton("↑上一个")
        self.btn_filt_next = QPushButton("↓下一个")
        self.filt_progress = QLabel("当前: -")
        self.btn_filt_prev.clicked.connect(lambda: self._nav_filtered(-1))
        self.btn_filt_next.clicked.connect(lambda: self._nav_filtered(1))
        self.nav_filter_row.addWidget(self.btn_filt_prev)
        self.nav_filter_row.addWidget(self.filt_progress, 1)
        self.nav_filter_row.addWidget(self.btn_filt_next)
        left_panel.addLayout(self.nav_filter_row)

        self.char_list = QListWidget()
        self.char_list.itemDoubleClicked.connect(self._on_char_double_clicked)

        self.char_list.setFont(QFont("Microsoft Yi Baiti", 16))
        self.char_list.currentRowChanged.connect(self._on_char_selected)
        left_panel.addWidget(self.char_list)

        self.progress_label = QLabel("已采集: 0 字 · 0 张图")
        left_panel.addWidget(self.progress_label)
        btn_refresh_list = QPushButton("🔄 实时更新列表颜色/数量")
        btn_refresh_list.setStyleSheet("background:#13C2C2;color:white;font-weight:bold;")
        btn_refresh_list.clicked.connect(self._refresh_list_live)
        left_panel.addWidget(btn_refresh_list)
        self.group_label = QLabel("当前组: 1")
        left_panel.addWidget(self.group_label)
        btn_next_group = QPushButton("完成本组 → 下一组")
        btn_next_group.clicked.connect(self._start_next_group)
        left_panel.addWidget(btn_next_group)
        btn_import_zip = QPushButton("导入 ZIP 续画")
        btn_import_zip.clicked.connect(self._import_zip_progress)
        left_panel.addWidget(btn_import_zip)

        btn_open_folder = QPushButton("打开数据文件夹")
        btn_open_folder.clicked.connect(self._open_data_folder)
        left_panel.addWidget(btn_open_folder)

        main_layout.addLayout(left_panel, 2)

        # ---- Center panel ----
        center_panel = QVBoxLayout()
        self.header_label = QLabel("当前书写: ꀀ (U+A000) · 本字第 1/1 张")
        self.header_label.setFont(QFont("Microsoft YaHei", 14, QFont.Weight.Bold))
        self.header_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center_panel.addWidget(self.header_label)

        tip = QLabel("提示：上下滑动/滚轮换字 · Shift+滚轮或左右滑换本字不同图 · 至少写 5 个字才能导出 ZIP")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#555;font-size:12px;")
        center_panel.addWidget(tip)

        # 田字格上方：左右切换同字多图
        img_nav = QHBoxLayout()
        self.btn_img_left = QPushButton("◀ 左（上一图）")
        self.btn_img_right = QPushButton("右（下一图） ▶")
        self.btn_img_left.clicked.connect(lambda: self._change_image(-1))
        self.btn_img_right.clicked.connect(lambda: self._change_image(1))
        img_nav.addWidget(self.btn_img_left)
        img_nav.addStretch()
        img_nav.addWidget(self.btn_img_right)
        center_panel.addLayout(img_nav)

        self.canvas = YiCanvasWidget()
        self.canvas.swipe_detected.connect(self._on_swipe)
        center_panel.addWidget(self.canvas, 1)

        # 田字格下方：上下切换彝文字
        char_nav = QHBoxLayout()
        self.btn_char_up = QPushButton("▲ 上（上一字）")
        self.btn_char_down = QPushButton("▼ 下（下一字）")
        self.btn_char_up.clicked.connect(lambda: self._change_char(-1))
        self.btn_char_down.clicked.connect(lambda: self._change_char(1))
        char_nav.addWidget(self.btn_char_up)
        char_nav.addStretch()
        char_nav.addWidget(self.btn_char_down)
        center_panel.addLayout(char_nav)

        action_bar = QHBoxLayout()
        btn_undo = QPushButton("撤销")
        btn_undo.clicked.connect(self.canvas.undo)
        btn_redo = QPushButton("重做")
        btn_redo.clicked.connect(self.canvas.redo)
        btn_clear = QPushButton("清空当前图")
        btn_clear.clicked.connect(self._clear_current_image)

        btn_new_img = QPushButton("＋ 新建本字图")
        btn_new_img.setStyleSheet("background:#6A1B9A;color:white;font-weight:bold;padding:6px;")
        btn_new_img.clicked.connect(self._add_new_image_for_char)

        btn_save_progress = QPushButton("保存进度")
        btn_save_progress.setStyleSheet("background:#0277BD;color:white;font-weight:bold;padding:6px;")
        btn_save_progress.clicked.connect(lambda: self._save_progress(show_msg=True))

        btn_next = QPushButton("下一字 →")
        btn_next.setStyleSheet("background:#2E7D32;color:white;font-weight:bold;padding:8px;")
        btn_next.clicked.connect(lambda: self._change_char(1))

        action_bar.addWidget(btn_undo)
        action_bar.addWidget(btn_redo)
        action_bar.addWidget(btn_clear)
        action_bar.addWidget(btn_new_img)
        action_bar.addWidget(btn_save_progress)
        action_bar.addWidget(btn_next, 2)
        center_panel.addLayout(action_bar)
        main_layout.addLayout(center_panel, 5)

        # ---- Right panel ----
        right_panel = QVBoxLayout()

        brush_box = QGroupBox("笔刷与输入设备")
        brush_layout = QVBoxLayout(brush_box)
        self.brush_combo = QComboBox()
        self.brush_combo.addItems([
            "钢笔 (压感粗细)", "毛笔 (墨韵笔锋)", "马克笔 (半透明方头)",
            "圆珠笔 (细锐均匀)", "铅笔 (颗粒质感)", "荧光笔 (宽幅高亮)", "橡皮擦"
        ])
        brush_keys = ["pen", "brush", "marker", "ballpoint", "pencil", "highlighter", "eraser"]
        self.brush_combo.currentIndexChanged.connect(
            lambda idx: setattr(self.canvas, "brush_type", brush_keys[idx])
        )
        brush_layout.addWidget(QLabel("选择笔刷:"))
        brush_layout.addWidget(self.brush_combo)

        # 笔画粗细：数字 + 减1/加1 + 主滑条 + 回正微调条（可改已绘）
        brush_layout.addWidget(QLabel("笔画粗细:"))
        width_row = QHBoxLayout()
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 80)
        self.width_spin.setValue(8)
        self.width_spin.valueChanged.connect(self._on_width_spin)
        btn_w_minus = QPushButton("减1")
        btn_w_plus = QPushButton("加1")
        btn_w_minus.clicked.connect(lambda: self.width_spin.setValue(max(1, self.width_spin.value() - 1)))
        btn_w_plus.clicked.connect(lambda: self.width_spin.setValue(self.width_spin.value() + 1))
        width_row.addWidget(self.width_spin)
        width_row.addWidget(btn_w_minus)
        width_row.addWidget(btn_w_plus)
        brush_layout.addLayout(width_row)
        self.width_slider = QSlider(Qt.Orientation.Horizontal)
        self.width_slider.setRange(1, 80)
        self.width_slider.setValue(8)
        self.width_slider.valueChanged.connect(self._on_width_slider)
        brush_layout.addWidget(self.width_slider)
        brush_layout.addWidget(QLabel("粗细微调（松手回正，作用于已绘笔画）:"))
        self.width_nudge = QSlider(Qt.Orientation.Horizontal)
        self.width_nudge.setRange(-100, 100)
        self.width_nudge.setValue(0)
        self.width_nudge.setToolTip("向右变粗、向左变细；松手回中间。最大约 ±1 档")
        self.width_nudge.sliderReleased.connect(self._on_width_nudge_release)
        brush_layout.addWidget(self.width_nudge)

        self.btn_del_stroke = QPushButton("删除笔画模式（点选笔画）")
        self.btn_del_stroke.setCheckable(True)
        self.btn_del_stroke.setStyleSheet("background:#CF1322;color:white;")
        self.btn_del_stroke.toggled.connect(self._on_delete_mode)
        brush_layout.addWidget(self.btn_del_stroke)
        btn_confirm_del = QPushButton("确定删除所选笔画")
        btn_confirm_del.clicked.connect(self._confirm_delete_strokes)
        brush_layout.addWidget(btn_confirm_del)
        brush_layout.addWidget(QLabel("提示: 右键笔画可删除/复制；可粘贴"))

        btn_color = QPushButton("选择墨水颜色")
        btn_color.clicked.connect(self._pick_color)
        brush_layout.addWidget(btn_color)
        brush_layout.addWidget(QLabel("支持: 鼠标 / 触摸屏 / 数位板压感"))
        right_panel.addWidget(brush_box)

        ghost_box = QGroupBox("田字格虚影辅助")
        ghost_layout = QVBoxLayout(ghost_box)
        chk_ghost = QCheckBox("显示彝文虚影")
        chk_ghost.setChecked(True)
        chk_ghost.toggled.connect(lambda c: (setattr(self.canvas, "show_ghost", c), self.canvas.update()))
        ghost_layout.addWidget(chk_ghost)

        chk_mode = QCheckBox("描红模式 (取消勾选→左上角临摹)")
        chk_mode.setChecked(True)
        chk_mode.toggled.connect(lambda c: (setattr(self.canvas, "trace_mode", c), self.canvas.update()))
        ghost_layout.addWidget(chk_mode)

        alpha_slider = QSlider(Qt.Orientation.Horizontal)
        alpha_slider.setRange(5, 60)
        alpha_slider.setValue(22)
        alpha_slider.valueChanged.connect(
            lambda v: (setattr(self.canvas, "ghost_opacity", v / 100.0), self.canvas.update())
        )
        ghost_layout.addWidget(QLabel("虚影透明度:"))
        ghost_layout.addWidget(alpha_slider)
        right_panel.addWidget(ghost_box)

        tools_box = QGroupBox("常用功能")
        tools_layout = QVBoxLayout(tools_box)

        btn_export_imgs = QPushButton("导出当前全部图片 (PNG+SVG)")
        btn_export_imgs.clicked.connect(self._export_all_images)
        tools_layout.addWidget(btn_export_imgs)

        btn_zip = QPushButton("打包导出 ZIP 压缩包")
        btn_zip.setStyleSheet("background-color: #1565C0; color: white; font-weight: bold; padding: 8px;")
        btn_zip.clicked.connect(self._export_zip)
        tools_layout.addWidget(btn_zip)

        btn_open_fonts = QPushButton("打开 fonts 字体文件夹")
        btn_open_fonts.setStyleSheet("background-color: #E65100; color: white; font-weight: bold; padding: 8px;")
        btn_open_fonts.clicked.connect(self._open_fonts_folder)
        tools_layout.addWidget(btn_open_fonts)

        btn_recog = QPushButton("手写识别测试 (相似度提示)")
        btn_recog.clicked.connect(self._test_recognition)
        tools_layout.addWidget(btn_recog)

        btn_ime = QPushButton("古彝文手写输入法 / 练习")
        btn_ime.setStyleSheet("background-color: #6A1B9A; color: white; font-weight: bold; padding: 8px;")
        btn_ime.clicked.connect(self._open_ime)
        tools_layout.addWidget(btn_ime)

        btn_sys_ime = QPushButton("手写彝文（软件外浮窗输入）")
        btn_sys_ime.setStyleSheet("background-color: #AD1457; color: white; font-weight: bold; padding: 8px;")
        btn_sys_ime.clicked.connect(self._open_sys_ime)
        tools_layout.addWidget(btn_sys_ime)

        tip_about = QLabel("贡献者信息、版本与教程请点右上角「关于软件」")
        tip_about.setWordWrap(True)
        tip_about.setStyleSheet("color:#666;font-size:11px;")
        tools_layout.addWidget(tip_about)

        right_panel.addWidget(tools_box)
        right_panel.addStretch()
        main_layout.addLayout(right_panel, 3)

    # ---------- Profile / Contributor ----------
    def _load_default_profile(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                # 兼容旧版两个字段；新版单个 contributor 字段
                if "contributor" in cfg and cfg.get("contributor"):
                    self.contributor_text = str(cfg.get("contributor", "")).strip()
                else:
                    parts = []
                    if cfg.get("social_id"):
                        parts.append(str(cfg["social_id"]).strip())
                    if cfg.get("social_name"):
                        parts.append(str(cfg["social_name"]).strip())
                    self.contributor_text = "，".join(p for p in parts if p)
            except Exception:
                pass

    def _save_default_profile(self, text: str | None = None):
        if text is not None:
            self.contributor_text = text.strip()
        if not self.contributor_text:
            QMessageBox.warning(self, "提示", "请填写贡献者名称或ID（多个用中文逗号，隔开）后再保存！")
            return False
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({"contributor": self.contributor_text}, f, ensure_ascii=False, indent=2)
        return True

    def _prompt_contributor_if_empty(self) -> bool:
        """保存进度/导出前：未填写则弹窗要求填写，填完才能继续。"""
        if self.contributor_text.strip():
            return True
        dlg = QDialog(self)
        dlg.setWindowTitle("请填写贡献者信息")
        dlg.setMinimumWidth(420)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(
            "保存进度或导出前必须填写贡献者信息。\n"
            "可填写贴吧ID、社交媒体名称等；多个名称或ID请用中文逗号「，」隔开。"
        ))
        edit = QLineEdit()
        edit.setPlaceholderText("例如：贴吧ID，昵称，抖音号")
        edit.setText(self.contributor_text)
        lay.addWidget(edit)
        btns = QHBoxLayout()
        ok = QPushButton("确定并继续")
        ok.setStyleSheet("background:#2E7D32;color:white;font-weight:bold;padding:6px;")
        cancel = QPushButton("取消")
        btns.addWidget(ok)
        btns.addWidget(cancel)
        lay.addLayout(btns)
        ok.clicked.connect(dlg.accept)
        cancel.clicked.connect(dlg.reject)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        text = edit.text().strip()
        if not text:
            QMessageBox.warning(self, "未填写", "贡献者信息不能为空，请重新填写。")
            return False
        self.contributor_text = text
        self._save_default_profile(self.contributor_text)
        return True

    def _validate_contributor(self) -> tuple[bool, str, str]:
        """返回 (ok, contributor_text, empty_name)。兼容旧 exporter 双参数接口。"""
        if not self._prompt_contributor_if_empty():
            return False, "", ""
        # 单字段：整段作为 social_id，social_name 留空
        return True, self.contributor_text.strip(), ""

    def _show_about_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"关于软件 · {APP_PRODUCT_NAME} v{APP_VERSION}")
        dlg.resize(520, 640)
        layout = QVBoxLayout(dlg)

        header = QLabel(f"{APP_PRODUCT_NAME}  v{APP_VERSION}")
        header.setFont(QFont("Microsoft YaHei", 16, QFont.Weight.Bold))
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(header)

        info = QLabel(
            f"产品名称：{APP_PRODUCT_NAME}\n"
            f"软件作用：{APP_DESCRIPTION}\n"
            f"文件版本：{APP_VERSION}\n"
            f"产品版本：{APP_VERSION}\n"
            f"软件语言：{APP_LANGUAGE}\n"
            f"版权：{APP_COPYRIGHT}\n"
            f"\n"
            f"{APP_PURPOSE}"
        )
        info.setWordWrap(True)
        info.setStyleSheet("background:#F5F5F5;padding:10px;border-radius:6px;")
        layout.addWidget(info)

        ban = QLabel("【特别强调】禁止商用！！！\n本软件及所有导出数据仅限非商业学习、研究与交流，严禁任何商业用途。")
        ban.setWordWrap(True)
        ban.setStyleSheet(
            "background:#FFEBEE;color:#B71C1C;font-weight:bold;padding:10px;"
            "border:2px solid #C62828;border-radius:6px;"
        )
        layout.addWidget(ban)

        tutorial = QLabel(APP_TUTORIAL)
        tutorial.setWordWrap(True)
        tutorial.setStyleSheet("padding:6px;")
        layout.addWidget(tutorial)

        contrib_box = QGroupBox("贡献者信息与导出")
        contrib_layout = QVBoxLayout(contrib_box)
        contrib_layout.addWidget(QLabel(
            "填写贡献者名称或ID（贴吧/社交媒体等）。多个请用中文逗号「，」隔开："
        ))
        self.about_contrib_edit = QLineEdit()
        self.about_contrib_edit.setPlaceholderText("例如：张三，贴吧ID123，抖音号xxx")
        self.about_contrib_edit.setText(self.contributor_text)
        contrib_layout.addWidget(self.about_contrib_edit)

        btn_save_default = QPushButton("保存为默认贡献者信息")
        btn_save_default.clicked.connect(lambda: self._on_about_save_default(dlg))
        contrib_layout.addWidget(btn_save_default)

        btn_export_imgs = QPushButton("导出当前全部图片 (PNG+SVG)")
        btn_export_imgs.clicked.connect(lambda: (self._sync_contrib_from_about(), self._export_all_images()))
        contrib_layout.addWidget(btn_export_imgs)

        btn_zip = QPushButton("打包导出 ZIP 压缩包")
        btn_zip.setStyleSheet("background-color: #1565C0; color: white; font-weight: bold; padding: 8px;")
        btn_zip.clicked.connect(lambda: (self._sync_contrib_from_about(), self._export_zip()))
        contrib_layout.addWidget(btn_zip)

        layout.addWidget(contrib_box)

        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(lambda: (self._sync_contrib_from_about(), dlg.accept()))
        layout.addWidget(btn_close)

        dlg.exec()
        self._sync_contrib_from_about()

    def _sync_contrib_from_about(self):
        if hasattr(self, "about_contrib_edit"):
            text = self.about_contrib_edit.text().strip()
            if text:
                self.contributor_text = text

    def _on_about_save_default(self, dlg):
        self._sync_contrib_from_about()
        if self._save_default_profile():
            QMessageBox.information(dlg, "保存成功", "已设为默认贡献者信息，下次打开软件将自动填充。")

    # ---------- Progress persistence ----------
    def _save_progress(self, show_msg: bool = False):
        # 用户主动保存进度时，必须已填写贡献者信息
        if show_msg:
            if not self._prompt_contributor_if_empty():
                return
        # First commit current canvas to drawings
        self._commit_current_canvas()
        self._sync_to_group()
        if hasattr(self, 'canvas'):
            self.saved_layout_meta = self.canvas.get_layout_meta()
        data = {
            "version": APP_VERSION,
            "current_char_idx": self.current_char_idx,
            "current_group": self.current_group,
            "groups": self.groups,
            "drawings": self.drawings,
            "img_indices": self.img_indices,
            "font_chosen": self.font_chosen,
            "layout_meta": self.canvas.get_layout_meta() if hasattr(self, "canvas") else {},
            "contributor": self.contributor_text,
            "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        try:
            with open(self.progress_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            if show_msg:
                QMessageBox.information(self, "进度已保存", f"已保存到\n{self.progress_path}")
        except Exception as e:
            if show_msg:
                QMessageBox.warning(self, "保存失败", str(e))

    def _load_progress(self):
        path = self.progress_path
        if not os.path.exists(path):
            # 兼容旧版进度文件
            old = os.path.join(self.data_dir, "progress_shyt_v101.json")
            if os.path.exists(old):
                path = old
            else:
                return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("contributor"):
                self.contributor_text = str(data["contributor"]).strip()
            self.font_chosen = {k: int(v) for k, v in data.get("font_chosen", {}).items()}
            if data.get("groups"):
                self.groups = data["groups"]
                self.current_group = int(data.get("current_group", 0))
                self.current_group = max(0, min(len(self.groups) - 1, self.current_group))
                self._sync_from_group()
            else:
                self.drawings = data.get("drawings", {})
                self.img_indices = {k: int(v) for k, v in data.get("img_indices", {}).items()}
                self.groups = [{"drawings": self.drawings, "img_indices": self.img_indices}]
                self.current_group = 0
            idx = int(data.get("current_char_idx", 0))
            self.current_char_idx = max(0, min(len(self.all_chars) - 1, idx))
            self.current_char_data = self.all_chars[self.current_char_idx]
            self.saved_layout_meta = data.get("layout_meta") or {}
            # 一次性把旧像素坐标迁移为 grid_norm_v1，避免每次打开再错位
            self._migrate_all_strokes_to_norm()
        except Exception as e:
            print(f"Load progress error: {e}")

    def keyPressEvent(self, event):
        key = event.key()
        mod = event.modifiers()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_W):
            self._nav_filtered(-1)
            return
        if key in (Qt.Key.Key_Down, Qt.Key.Key_S):
            self._nav_filtered(1)
            return
        if key == Qt.Key.Key_Space:
            self._save_and_next_filtered()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):

        self._save_progress(show_msg=False)
        event.accept()

    # ---------- Drawing management ----------
    def _commit_current_canvas(self, allow_empty_overwrite: bool = False):
        """将当前画布写入 drawings。默认禁止用空笔画覆盖已有非空样本，防止切字/重载时内容消失。"""
        hx = self.current_char_data["hex"]
        if hx not in self.drawings:
            self.drawings[hx] = []
        idx = self.img_indices.get(hx, 0)
        strokes_data = self.canvas.get_strokes_data()
        while len(self.drawings[hx]) <= idx:
            self.drawings[hx].append([])
        prev = self.drawings[hx][idx] if idx < len(self.drawings[hx]) else []
        prev_nonempty = bool(prev) and any(
            (isinstance(s, dict) and s.get("points")) or (not isinstance(s, dict) and getattr(s, "points", None))
            for s in (prev or [])
        )
        if strokes_data:
            self.drawings[hx][idx] = strokes_data
        elif allow_empty_overwrite or not prev_nonempty:
            self.drawings[hx][idx] = strokes_data
        # else: 保留 prev，避免误清空

    def _load_current_image(self):
        hx = self.current_char_data["hex"]
        imgs = self.drawings.get(hx, [])
        idx = self.img_indices.get(hx, 0)
        self.canvas.set_character(self.current_char_data["char"], font_file=self.current_char_data.get("source_font"), keep_strokes=True)
        if imgs and 0 <= idx < len(imgs):
            self.canvas.load_strokes(imgs[idx], layout_meta=getattr(self, 'saved_layout_meta', None))
        else:
            self.canvas.clear_canvas()
            if hx not in self.drawings:
                self.drawings[hx] = [[]]
            self.img_indices[hx] = 0

    def _add_new_image_for_char(self):
        self._commit_current_canvas()
        hx = self.current_char_data["hex"]
        if hx not in self.drawings:
            self.drawings[hx] = []
        self.drawings[hx].append([])
        self.img_indices[hx] = len(self.drawings[hx]) - 1
        self.canvas.clear_canvas()
        self._recompute_filtered()
        self._reload_list_from_filter()
        self._refresh_ui_state()

    def _clear_current_image(self):
        self.canvas.clear_canvas()
        self._commit_current_canvas(allow_empty_overwrite=True)

    def _count_unique_chars(self) -> int:
        return sum(1 for lst in self.drawings.values() if any(len(s) > 0 for s in lst))

    def _count_total_images(self) -> int:
        return sum(sum(1 for s in lst if s) for lst in self.drawings.values())



    def _sync_from_group(self):
        g = self.groups[self.current_group]
        self.drawings = g.setdefault("drawings", {})
        self.img_indices = g.setdefault("img_indices", {})

    def _sync_to_group(self):
        self._commit_current_canvas()
        while len(self.groups) <= self.current_group:
            self.groups.append({"drawings": {}, "img_indices": {}})
        self.groups[self.current_group] = {
            "drawings": self.drawings,
            "img_indices": self.img_indices,
        }

    def _group_complete(self, gidx: int | None = None) -> bool:
        if gidx is None:
            gidx = self.current_group
        if gidx >= len(self.groups):
            return False
        d = self.groups[gidx].get("drawings", {})
        n = 0
        for ch in self.all_chars:
            imgs = d.get(ch["hex"], [])
            if any(s for s in imgs):
                n += 1
        return n >= max(1, self.total_chars if getattr(self, 'total_chars', 0) else len(self.all_chars))

    def _start_next_group(self):
        self._sync_to_group()
        if not self._group_complete():
            QMessageBox.warning(self, "本组未完成", f"当前组尚未写满 {len(self.all_chars)} 字，不能开始下一组。")
            return
        self.groups.append({"drawings": {}, "img_indices": {}})
        self.current_group = len(self.groups) - 1
        self._sync_from_group()
        self.current_char_idx = 0
        self.current_char_data = self.all_chars[0]
        self._load_current_image()
        self._recompute_filtered()
        self._reload_list_from_filter()
        self._refresh_ui_state()
        QMessageBox.information(self, "新组", f"已开始第 {self.current_group + 1} 组绘画。")



    def _migrate_all_strokes_to_norm(self):
        """将各组中仍为像素坐标的笔画转为 grid_norm_v1 并写回，永久消除位移。"""
        meta = getattr(self, "saved_layout_meta", None) or {}
        changed = False
        for g in self.groups:
            drawings = g.get("drawings") or {}
            for hx, imgs in list(drawings.items()):
                new_imgs = []
                for img in imgs:
                    if not img:
                        new_imgs.append(img)
                        continue
                    new_strokes = []
                    for d in img:
                        if not isinstance(d, dict):
                            new_strokes.append(d)
                            continue
                        if d.get("coord_space") == "grid_norm_v1":
                            new_strokes.append(d)
                            continue
                        st = Stroke.from_dict(d, layout_meta=meta)
                        nd = st.to_dict()
                        new_strokes.append(nd)
                        changed = True
                    new_imgs.append(new_strokes)
                drawings[hx] = new_imgs
            g["drawings"] = drawings
        self._sync_from_group()
        if changed:
            try:
                self._save_progress(show_msg=False)
            except Exception:
                pass


    def _on_char_double_clicked(self, item: QListWidgetItem):
        """搜索后双击列表项：跳转到该字在全库中的位置并进入书写。"""
        ch = item.data(Qt.ItemDataRole.UserRole)
        if not ch:
            return
        self._commit_current_canvas()
        # find global index
        hx = ch.get("hex")
        for i, c in enumerate(self.all_chars):
            if c.get("hex") == hx:
                self.current_char_idx = i
                self.current_char_data = c
                break
        self.filter_key = "all"
        for k, btn in getattr(self, "stat_buttons", {}).items():
            btn.setChecked(k == "all")
        self._recompute_filtered()
        self._reload_list_from_filter()
        if self.current_char_idx in self.filtered_indices:
            self.filter_pos = self.filtered_indices.index(self.current_char_idx)
        self._load_current_image()
        self._refresh_ui_state()
        # select in list
        for row in range(self.char_list.count()):
            it = self.char_list.item(row)
            if it and it.data(Qt.ItemDataRole.UserRole).get("hex") == hx:
                self.char_list.setCurrentRow(row)
                self.char_list.scrollToItem(it)
                break

    def _sample_count(self, hex_code: str) -> int:
        imgs = self.drawings.get(hex_code, [])
        return sum(1 for s in imgs if s)

    def _all_counts(self) -> dict[str, int]:
        return {ch["hex"]: self._sample_count(ch["hex"]) for ch in self.all_chars}

    def _recompute_filtered(self):
        kw = self.search_input.text().strip().upper() if hasattr(self, "search_input") else ""
        indices = []
        for i, ch in enumerate(self.all_chars):
            if kw:
                if not (kw in ch["char"] or kw in ch["code"] or kw in ch["pinyin"] or kw in ch["hex"]):
                    continue
            cnt = self._sample_count(ch["hex"])
            lv = level_for_count(cnt)
            if self.filter_key != "all" and lv["key"] != self.filter_key:
                continue
            indices.append(i)
        self.filtered_indices = indices
        # keep filter_pos valid
        if self.current_char_idx in self.filtered_indices:
            self.filter_pos = self.filtered_indices.index(self.current_char_idx)
        else:
            self.filter_pos = 0

    def _set_filter(self, key: str):
        self.filter_key = key
        for k, btn in self.stat_buttons.items():
            btn.setChecked(k == key)
            if k == key:
                btn.setStyleSheet("padding:2px 4px;font-size:11px;font-weight:bold;background:#E6F7FF;")
            else:
                btn.setStyleSheet("padding:2px 4px;font-size:11px;")
        self._recompute_filtered()
        self._reload_list_from_filter()
        if self.filtered_indices:
            self._goto_filtered_pos(0)
        self._update_stats_labels()

    def _update_stats_labels(self):
        buckets = {"zero": 0, "red": 0, "orange": 0, "green": 0, "blue": 0, "purple": 0}
        for ch in self.all_chars:
            k = level_for_count(self._sample_count(ch["hex"]))["key"]
            buckets[k] = buckets.get(k, 0) + 1
        labels = {
            "all": f"全部:{len(self.all_chars)}",
            "zero": f"⚫0份:{buckets['zero']}",
            "red": f"🔴1-9:{buckets['red']}",
            "orange": f"🟡10-29:{buckets['orange']}",
            "green": f"🟢30-49:{buckets['green']}",
            "blue": f"🔵50-99:{buckets['blue']}",
            "purple": f"🟣≥100:{buckets['purple']}",
        }
        for k, btn in self.stat_buttons.items():
            btn.setText(labels.get(k, k))
        y = len(self.filtered_indices)
        x = self.filter_pos + 1 if y else 0
        self.filt_progress.setText(f"当前: 第 {x} / {y} 个")

    def _reload_list_from_filter(self):
        self.char_list.blockSignals(True)
        self.char_list.clear()
        for i in self.filtered_indices:
            ch = self.all_chars[i]
            cnt = self._sample_count(ch["hex"])
            lv = level_for_count(cnt)
            text = f"{lv['emoji']}{cnt}  {ch['char']}  [{ch['code']}] {ch.get('pinyin','')}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, ch)
            item.setForeground(QBrush(QColor(lv["color"])))
            try:
                fnt = font_for_char(ch["char"], 22, ch.get("source_font"), for_ui_mix=True)
                item.setFont(fnt)
            except Exception:
                pass
            self.char_list.addItem(item)
        self.char_list.blockSignals(False)
        self._update_stats_labels()

    def _goto_filtered_pos(self, pos: int):
        if not self.filtered_indices:
            return
        pos = max(0, min(len(self.filtered_indices) - 1, pos))
        self.filter_pos = pos
        idx = self.filtered_indices[pos]
        self._commit_current_canvas()
        self.current_char_idx = idx
        self.current_char_data = self.all_chars[idx]
        self.char_list.blockSignals(True)
        # select matching row in list
        for row in range(self.char_list.count()):
            it = self.char_list.item(row)
            if it and it.data(Qt.ItemDataRole.UserRole).get("hex") == self.current_char_data["hex"]:
                self.char_list.setCurrentRow(row)
                break
        self.char_list.blockSignals(False)
        self._load_current_image()
        self._refresh_ui_state()
        self._update_stats_labels()
        self._update_stats_labels()

    def _nav_filtered(self, delta: int):
        if not self.filtered_indices:
            return
        self._goto_filtered_pos(self.filter_pos + delta)

    def _save_and_next_filtered(self):
        """空格：若有笔迹则记为一张样本，并跳到筛选列表下一个同区间字。"""
        hx = self.current_char_data["hex"]
        before_key = level_for_count(self._sample_count(hx))["key"]
        if self.canvas.has_content():
            self._commit_current_canvas()
            # start a new blank slot so next writing is another sample
            if hx not in self.drawings:
                self.drawings[hx] = []
            self.drawings[hx].append([])
            self.img_indices[hx] = len(self.drawings[hx]) - 1
            self.canvas.clear_canvas()
        after_key = level_for_count(self._sample_count(hx))["key"]
        self._recompute_filtered()
        self._reload_list_from_filter()
        # left current filter interval?
        if self.filter_key != "all" and after_key != self.filter_key:
            if not self.filtered_indices:
                QMessageBox.information(self, "本区间已全部补完！", "当前颜色筛选区间内已无剩余字符。")
                self._update_stats_labels()
                return
            self._goto_filtered_pos(min(self.filter_pos, len(self.filtered_indices) - 1))
        elif self.current_char_idx in self.filtered_indices:
            pos = self.filtered_indices.index(self.current_char_idx)
            if pos + 1 < len(self.filtered_indices):
                self._goto_filtered_pos(pos + 1)
            else:
                QMessageBox.information(self, "本区间已全部补完！", "已到当前筛选区间最后一个字。")
        elif self.filtered_indices:
            self._goto_filtered_pos(min(self.filter_pos, len(self.filtered_indices) - 1))
        self._update_stats_labels()


    def _refresh_ui_state(self):
        hx = self.current_char_data["hex"]
        imgs = self.drawings.get(hx, [])
        idx = self.img_indices.get(hx, 0)
        n_imgs = max(1, len(imgs))
        has_content = any(len(s) > 0 for s in imgs) if imgs else False
        self.header_label.setText(
            f"当前书写: {self.current_char_data['char']}  "
            f"({self.current_char_data['code']} · {self.current_char_data.get('pinyin','')})  "
            f"[本字第 {idx+1}/{n_imgs} 张{' · 有内容' if has_content else ''}]"
        )
        try:
            # Mixed Chinese + Yi glyph: must merge CJK UI font
            self.header_label.setFont(
                font_for_char(
                    self.current_char_data["char"], 22,
                    self.current_char_data.get("source_font"),
                    for_ui_mix=True,
                )
            )
        except Exception:
            self.header_label.setFont(ui_font(14, bold=True))
        uniq = self._count_unique_chars()
        total_img = self._count_total_images()
        self.progress_label.setText(f"已采集: {uniq} 字 · {total_img} 张图  (需≥{MIN_CHARS_FOR_EXPORT}字可导出ZIP)")

    # ---------- Navigation ----------
    def _on_swipe(self, direction: str):
        if direction in ("up", "down"):
            self._change_char(-1 if direction == "up" else 1)
        elif direction in ("left", "right"):
            self._change_image(-1 if direction == "left" else 1)

    def _change_char(self, delta: int):
        self._commit_current_canvas()
        new_idx = self.current_char_idx + delta
        if 0 <= new_idx < len(self.all_chars):
            self.current_char_idx = new_idx
            self.current_char_data = self.all_chars[new_idx]
            # Sync list selection without recursive trigger if possible
            self.char_list.blockSignals(True)
            self.char_list.setCurrentRow(new_idx)
            self.char_list.blockSignals(False)
            self._load_current_image()
            self._refresh_ui_state()
            self._save_progress(show_msg=False)

    def _change_image(self, delta: int):
        self._commit_current_canvas()
        hx = self.current_char_data["hex"]
        imgs = self.drawings.get(hx, [[]])
        if not imgs:
            self.drawings[hx] = [[]]
            imgs = self.drawings[hx]
        cur = self.img_indices.get(hx, 0)
        new_idx = max(0, min(len(imgs) - 1, cur + delta))
        self.img_indices[hx] = new_idx
        self._load_current_image()
        self._refresh_ui_state()
        self._update_stats_labels()

    def _on_char_selected(self, row: int):
        if row < 0:
            return
        self._commit_current_canvas()
        item_data = self.char_list.item(row).data(Qt.ItemDataRole.UserRole)
        self.current_char_data = item_data
        # Find index in all_chars
        for i, c in enumerate(self.all_chars):
            if c["hex"] == item_data["hex"]:
                self.current_char_idx = i
                break
        self._load_current_image()
        self._refresh_ui_state()
        self._update_stats_labels()

    def _load_char_list(self, items):
        # items ignored for full list — use filter pipeline
        self._recompute_filtered()
        self._reload_list_from_filter()
        if self.filtered_indices:
            if self.current_char_idx in self.filtered_indices:
                self.filter_pos = self.filtered_indices.index(self.current_char_idx)
            self._goto_filtered_pos(self.filter_pos)

    def _on_search(self, text: str):
        self._recompute_filtered()
        self._reload_list_from_filter()


    def _on_width_spin(self, v: int):
        self.canvas.base_width = float(v)
        self.width_slider.blockSignals(True)
        self.width_slider.setValue(v)
        self.width_slider.blockSignals(False)

    def _on_width_slider(self, v: int):
        self.canvas.base_width = float(v)
        self.width_spin.blockSignals(True)
        self.width_spin.setValue(v)
        self.width_spin.blockSignals(False)

    def _on_width_nudge_release(self):
        """滑动幅度映射为约 ±1 档粗细，应用到已有笔画，然后回正。"""
        val = self.width_nudge.value()  # -100..100
        # max one unit: factor between ~0.9 and 1.1
        factor = 1.0 + (val / 100.0) * 0.10
        self.canvas.scale_all_stroke_widths(factor)
        # also nudge current setting by ±1 max
        delta = 1 if val > 15 else (-1 if val < -15 else 0)
        if delta:
            self.width_spin.setValue(max(1, self.width_spin.value() + delta))
        self.width_nudge.blockSignals(True)
        self.width_nudge.setValue(0)
        self.width_nudge.blockSignals(False)
        self._commit_current_canvas()

    def _on_delete_mode(self, on: bool):
        self.canvas.set_delete_mode(on)
        if on:
            QMessageBox.information(self, "删除笔画", "请在田字格内点击要删除的笔画（可多选），再点「确定删除所选笔画」。\n右键笔画也可删除或复制。")

    def _confirm_delete_strokes(self):
        if not self.canvas.selected_stroke_indices:
            QMessageBox.information(self, "提示", "未选中笔画。")
            return
        self.canvas.delete_selected_strokes()
        self.btn_del_stroke.setChecked(False)
        self.canvas.set_delete_mode(False)
        self._commit_current_canvas()

    def _pick_color(self):
        color = QColorDialog.getColor(self.canvas.brush_color, self)
        if color.isValid():
            self.canvas.brush_color = color

    def _open_data_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.data_dir))

    # ---------- Export ----------
    def _export_all_images(self):
        ok, sid, sname = self._validate_contributor()
        if not ok:
            return
        self._commit_current_canvas()
        count = 0
        for ch in self.all_chars:
            hx = ch["hex"]
            imgs = self.drawings.get(hx, [])
            for i, strokes_data in enumerate(imgs):
                if not strokes_data:
                    continue
                # Temporarily load and save
                self.canvas.load_strokes(strokes_data)
                save_sample_dual_format(self.canvas, self.data_dir, ch, sid, sname, img_index=i, color_name=level_for_count(self._sample_count(ch['hex']))['name'])
                count += 1
        self._load_current_image()
        QMessageBox.information(self, "导出完成", f"已导出 {count} 组 PNG+SVG 到\n{self.data_dir}")

    def _export_zip(self):
        ok, sid, sname = self._validate_contributor()
        if not ok:
            return
        uniq = self._count_unique_chars()
        if uniq < MIN_CHARS_FOR_EXPORT:
            QMessageBox.warning(
                self, "字数不足",
                f"当前仅完成 {uniq} 个不同彝文字。\n至少需要 {MIN_CHARS_FOR_EXPORT} 个字才能导出 ZIP。\n请继续绘画！"
            )
            return
        self._sync_to_group()
        self._commit_current_canvas()
        # 导出所有组的样本
        for gi, g in enumerate(self.groups):
            drawings = g.get("drawings", {})
            for ch in self.all_chars:
                hx = ch["hex"]
                imgs = drawings.get(hx, [])
                for i, strokes_data in enumerate(imgs):
                    if not strokes_data:
                        continue
                    self.canvas.load_strokes(strokes_data)
                    cnt = sum(1 for s in imgs if s)
                    save_sample_dual_format(
                        self.canvas, self.data_dir, ch, sid, sname,
                        img_index=i,
                        color_name=level_for_count(cnt)["name"] + f"_组{gi+1}",
                    )
        self._sync_from_group()
        self._load_current_image()

        tag = build_contributor_tag(sid, sname)
        default_name = f"shytbburmabbur_v{APP_VERSION}_{tag}.zip"
        zip_path, _ = QFileDialog.getSaveFileName(self, "保存手写数据集 ZIP", default_name, "ZIP 压缩包 (*.zip)")
        if zip_path:
            total = export_dataset_zip(self.data_dir, zip_path, sid, sname, version=APP_VERSION, progress_json=self.progress_path)
            QMessageBox.information(
                self, "打包成功",
                f"成功打包 {total} 组（SVG + PNG）手写数据！\n保存路径：{zip_path}\n\n"
                "请将此压缩包上传百度网盘并回帖分享链接。"
            )

    def _open_fonts_folder(self):
        fonts_dir = resource_path("fonts")
        if not os.path.isdir(fonts_dir):
            # 开发目录
            fonts_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
        os.makedirs(fonts_dir, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(fonts_dir))

    def _export_font(self):
        QMessageBox.information(
            self, "已取消手写造字",
            "已取消「从手写样本生成 TTF」功能。\n\n"
            "请将古彝文两个字体文件放到软件 fonts 文件夹中，"
            "与虚影显示配合使用。分卷压缩包请先合并再解压。"
        )


    def _refresh_list_live(self):
        self._commit_current_canvas()
        self._recompute_filtered()
        self._reload_list_from_filter()
        self._update_stats_labels()
        self._refresh_ui_state()
        self.group_label.setText(f"当前组: {self.current_group + 1} / {len(self.groups)}")
        QMessageBox.information(self, "已更新", "列表数量与颜色已按最新绘画实时刷新。")

    def _import_zip_progress(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入续画 ZIP", "", "ZIP (*.zip)")
        if not path:
            return
        import zipfile, tempfile, shutil
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = zf.namelist()
                # prefer progress json
                prog = [
                    n for n in names
                    if n.endswith("progress_shyt_v102.json")
                    or n.endswith("progress_shyt_v101.json")
                    or n.endswith("progress_shyt_v100.json")
                    or n.endswith("progress.json")
                ]
                if prog:
                    raw = zf.read(prog[0])
                    data = json.loads(raw.decode("utf-8"))
                    if data.get("groups"):
                        self.groups = data["groups"]
                        self.current_group = int(data.get("current_group", 0))
                        self._sync_from_group()
                    else:
                        self.drawings = data.get("drawings", {})
                        self.img_indices = {k: int(v) for k, v in data.get("img_indices", {}).items()}
                        self.groups = [{"drawings": self.drawings, "img_indices": self.img_indices}]
                        self.current_group = 0
                    self.current_char_idx = int(data.get("current_char_idx", 0))
                    self.current_char_data = self.all_chars[min(self.current_char_idx, len(self.all_chars)-1)]
                    self.saved_layout_meta = data.get("layout_meta") or {}
                    self._migrate_all_strokes_to_norm()
                    self._load_current_image()
                    self._refresh_list_live()
                    QMessageBox.information(self, "导入成功", "已从 ZIP 内进度文件恢复，可继续绘画。")
                    return
                # else: count png samples by hex into a new/merged group
                from collections import defaultdict
                counts = defaultdict(int)
                for n in names:
                    base = n.split("/")[-1]
                    if base.lower().endswith(".png") and len(base) >= 4:
                        hx = base[:4].upper()
                        if all(c in "0123456789ABCDEF" for c in hx):
                            counts[hx] += 1
                if not counts:
                    QMessageBox.warning(self, "无法导入", "ZIP 中未找到 progress JSON 或可识别的样本文件名。")
                    return
                # merge into current group as empty placeholders to reflect counts visually
                for hx, c in counts.items():
                    slots = self.drawings.get(hx, [])
                    # add placeholder non-empty markers (minimal stroke) for count
                    while len(slots) < c:
                        slots.append([{"brush_type": "pen", "color": "#FF111111", "base_width": 1, "opacity": 1, "points": [[0,0,0.5]]}])
                    self.drawings[hx] = slots
                self._sync_to_group()
                self._refresh_list_live()
                QMessageBox.information(
                    self, "部分导入",
                    f"已根据 ZIP 内 PNG 文件名统计到 {len(counts)} 个字的样本数量并合并到当前组。\n"
                    "完整笔画需使用含 progress_shyt_v102.json（或旧版 v101）的 ZIP 才能恢复。"
                )
        except Exception as e:
            QMessageBox.warning(self, "导入失败", str(e))


    def _open_sys_ime(self):
        self._commit_current_canvas()
        self._sync_to_group()
        # 合并所有组样本供识别
        merged = {}
        for g in self.groups:
            d = g.get("drawings", {})
            for hx, imgs in d.items():
                merged.setdefault(hx, [])
                for im in imgs:
                    if im:
                        merged[hx].append(im)
        if not any(merged.values()):
            QMessageBox.warning(self, "无样本", "请先在本软件中采集彝文绘画，再使用「手写彝文」浮窗。")
            return
        if not hasattr(self, "_ime_panel") or self._ime_panel is None:
            self._ime_panel = HandwriteYiImePanel(None, merged, self.ime_engine)
        else:
            self._ime_panel.set_drawings(merged)
        self._ime_panel.show()
        self._ime_panel.raise_()
        self._ime_panel.activateWindow()

    def _open_ime(self):

        self._commit_current_canvas()
        if not self.ime_engine.is_ime_unlocked(self.drawings):
            done = self.ime_engine.count_complete_chars(self.drawings)
            QMessageBox.warning(
                self, "手写输入法未解锁",
                f"需写完一套完整 {len(self.all_chars)} 个古彝文字后才能开启手写输入法。\n"
                f"当前进度: {done}/{len(self.all_chars)}\n\n"
                "请继续采集，每个字至少保留一张有效绘画。"
            )
            return
        dlg = ImePracticeDialog(self, self.drawings, self.ime_engine)
        dlg.exec()
        self._load_current_image()
        self._refresh_ui_state()
        self._update_stats_labels()

    def _test_recognition(self):
        """Simple handwriting similarity test against saved samples of current char."""
        self._commit_current_canvas()
        hx = self.current_char_data["hex"]
        imgs = self.drawings.get(hx, [])
        current = self.canvas.get_strokes_data()
        if not current:
            QMessageBox.information(self, "提示", "请先在画布上写一些笔画再测试。")
            return
        if not imgs or all(not s for s in imgs):
            QMessageBox.information(
                self, "提示",
                f"当前字「{self.current_char_data['char']}」还没有保存任何样本。\n"
                "请先用「＋ 新建本字图」或切换后再回来积累样本。"
            )
            return

        scores = []
        for i, sample in enumerate(imgs):
            if not sample:
                continue
            # Convert current and sample to Stroke for the helper
            sim = strokes_similarity(
                [Stroke.from_dict(d) for d in current],
                [Stroke.from_dict(d) for d in sample]
            )
            scores.append((i, sim))

        if not scores:
            QMessageBox.information(self, "结果", "没有可比较的样本。")
            return

        scores.sort(key=lambda x: -x[1])
        best_idx, best_score = scores[0]
        high_count = sum(1 for _, s in scores if s > 0.75)

        msg = f"与本字已有样本的最高相似度：{best_score:.1%}（第 {best_idx+1} 张）\n"
        if best_score < 0.45:
            msg += "\n⚠️ 相似度偏低，建议多画几张本字样本，提升识别稳定性。"
        elif high_count >= 3:
            msg += f"\nℹ️ 有 {high_count} 张样本相似度都较高，可适当减少重复，或换其他字继续。"
        else:
            msg += "\n✓ 匹配正常，可继续积累其他字。"
        QMessageBox.information(self, "手写识别测试结果", msg)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(ui_font(13))

    icon_file = resource_path(os.path.join("assets", "app_icon.png"))
    if os.path.exists(icon_file):
        app.setWindowIcon(QIcon(icon_file))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
