"""
「手写古彝文」浮窗输入法面板（应用外可用）
- 置顶小窗：手写 → 按绘画资料库相似度列出候选 → 点击插入到当前前台窗口
- Windows 下用 user32 SendInput 注入 Unicode
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QListWidget, QListWidgetItem, QMessageBox
)

from canvas_widget import YiCanvasWidget, Stroke
from ime_engine import ImeEngine


def send_unicode_text(text: str) -> bool:
    """向当前前台窗口注入 Unicode 文本（Windows）。"""
    if not text:
        return False
    try:
        user32 = ctypes.windll.user32
        INPUT_KEYBOARD = 1
        KEYEVENTF_UNICODE = 0x0004
        KEYEVENTF_KEYUP = 0x0002

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [
                ("wVk", wintypes.WORD),
                ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
            ]

        class INPUT(ctypes.Structure):
            class _I(ctypes.Union):
                _fields_ = [("ki", KEYBDINPUT)]
            _anonymous_ = ("i",)
            _fields_ = [("type", wintypes.DWORD), ("i", _I)]

        inputs = []
        for ch in text:
            code = ord(ch)
            down = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, None))
            up = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, None))
            inputs.append(down)
            inputs.append(up)

        n = len(inputs)
        arr = (INPUT * n)(*inputs)
        sent = user32.SendInput(n, ctypes.byref(arr), ctypes.sizeof(INPUT))
        return sent == n
    except Exception:
        return False


class HandwriteYiImePanel(QDialog):
    """手写古彝文 — 可在软件外使用的浮窗。"""

    def __init__(self, parent, drawings: dict, engine: ImeEngine | None = None):
        super().__init__(parent)
        self.setWindowTitle("手写古彝文")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(420, 560)
        self.drawings = drawings
        self.engine = engine or ImeEngine()
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        tip = QLabel(
            "在框内书写古彝文，点「识别」按绘画资料相似度列出候选；\n"
            "点候选或「输出」将文字发送到当前其他软件的光标处。"
        )
        tip.setWordWrap(True)
        lay.addWidget(tip)

        self.canvas = YiCanvasWidget()
        self.canvas.show_ghost = False
        self.canvas.setMinimumHeight(280)
        lay.addWidget(self.canvas, 1)

        row = QHBoxLayout()
        b_clear = QPushButton("清空")
        b_undo = QPushButton("撤销")
        b_rec = QPushButton("识别")
        b_rec.setStyleSheet("background:#6A1B9A;color:white;font-weight:bold;")
        b_clear.clicked.connect(self.canvas.clear_canvas)
        b_undo.clicked.connect(self.canvas.undo)
        b_rec.clicked.connect(self._recognize)
        row.addWidget(b_undo)
        row.addWidget(b_clear)
        row.addWidget(b_rec, 2)
        lay.addLayout(row)

        self.cand_list = QListWidget()
        self.cand_list.setFont(QFont("Microsoft Yi Baiti", 22))
        self.cand_list.itemClicked.connect(self._on_pick)
        lay.addWidget(self.cand_list)

        self.status = QLabel("就绪")
        lay.addWidget(self.status)

    def set_drawings(self, drawings: dict):
        self.drawings = drawings

    def _recognize(self):
        data = self.canvas.get_strokes_data()
        if not data:
            self.status.setText("请先书写")
            return
        strokes = [Stroke.from_dict(d) for d in data]
        # 需有一定样本
        ranked = self.engine.match_single_char(strokes, self.drawings, candidates=None, top_k=12)
        self.cand_list.clear()
        if not ranked:
            self.status.setText("无匹配：请先在主程序采集足够彝文绘画样本")
            return
        for ch, score in ranked:
            item = QListWidgetItem(f"{ch}    {score:.0%}")
            item.setData(Qt.ItemDataRole.UserRole, ch)
            self.cand_list.addItem(item)
        self.status.setText(f"候选 {len(ranked)} 个 — 点击输出到其他软件")

    def _on_pick(self, item: QListWidgetItem):
        ch = item.data(Qt.ItemDataRole.UserRole)
        if not ch:
            return
        # 稍延时让用户切回目标窗口
        self.status.setText(f"0.4 秒后输出「{ch}」到前台窗口…")
        QTimer.singleShot(400, lambda: self._emit(ch))

    def _emit(self, ch: str):
        ok = send_unicode_text(ch)
        if ok:
            self.status.setText(f"已输出：{ch}")
            self.canvas.clear_canvas()
        else:
            QMessageBox.warning(
                self, "输出失败",
                "无法向其他窗口注入文字（可能非 Windows 或权限不足）。\n"
                "可复制候选字符后手动粘贴。"
            )
