"""
古彝文手写输入法 / 练习引擎 (v1.0.3)
- 资料库：内置随机音节组合 + 可导入 TXT
- 识别：用已绘画样本做简单相似度匹配
- 需写完 1165 字后才允许开启输入法模式
"""
from __future__ import annotations

import os
import random
import re
from collections import Counter
from typing import Optional

from yi_chars import get_all_yi_characters
from canvas_widget import Stroke
from exporter import strokes_similarity


def _default_yi_chars():
    try:
        from yi_chars import get_all_yi_characters
        xs = [c["char"] for c in get_all_yi_characters()]
        if xs:
            return xs
    except Exception:
        pass
    return [chr(c) for c in range(0xA000, 0xA48C + 1)]

YI_CHARS = _default_yi_chars()


def is_yi_char(ch: str) -> bool:
    """古彝文可能在 PUA 或各平面；凡非 ASCII 控制字符且可显示的均允许。"""
    if not ch:
        return False
    o = ord(ch[0])
    if o < 32 or o == 0x7F:
        return False
    # 排除仅空白
    if ch.isspace():
        return False
    return True


def extract_yi_from_text(text: str) -> list[str]:
    """从任意文本中提取古彝文字符序列。"""
    return [c for c in text if is_yi_char(c)]


def load_txt_corpus(path: str) -> list[str]:
    """导入 TXT：按行切分，每行提取彝文作为一个练习条目；无彝文则跳过。"""
    items = []
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            yi = extract_yi_from_text(line)
            if yi:
                items.append("".join(yi))
            # 也允许整行原样作为提示（若含彝文）
            elif any(is_yi_char(c) for c in line):
                items.append("".join(extract_yi_from_text(line)))
    return items


def generate_random_phrases(n: int = 30, min_len: int = 2, max_len: int = 6) -> list[str]:
    """随机组合音节成「词/句」（无实际语意），用于练习资料库。"""
    phrases = []
    for _ in range(n):
        length = random.randint(min_len, max_len)
        phrases.append("".join(random.choice(YI_CHARS) for _ in range(length)))
    return phrases


class ImeEngine:
    def __init__(self):
        self.all_chars = get_all_yi_characters()
        self.hex_to_char = {c["hex"]: c["char"] for c in self.all_chars}
        self.char_to_hex = {c["char"]: c["hex"] for c in self.all_chars}
        # 资料库：练习用短语列表
        self.corpus: list[str] = generate_random_phrases(40)
        self.imported_path: Optional[str] = None

    def reset_builtin_corpus(self):
        self.corpus = generate_random_phrases(40)
        self.imported_path = None

    def import_txt(self, path: str) -> int:
        items = load_txt_corpus(path)
        if items:
            self.corpus = items
            self.imported_path = path
        return len(items)

    def random_prompt(self) -> str:
        if not self.corpus:
            self.reset_builtin_corpus()
        return random.choice(self.corpus)

    def count_complete_chars(self, drawings: dict) -> int:
        """有至少一张非空图的字数。"""
        n = 0
        for ch in self.all_chars:
            hx = ch["hex"]
            imgs = drawings.get(hx, [])
            if any(len(s) > 0 for s in imgs):
                n += 1
        return n

    def is_ime_unlocked(self, drawings: dict) -> bool:
        return self.count_complete_chars(drawings) >= max(1, len(self.all_chars))

    def match_single_char(
        self,
        strokes: list,
        drawings: dict,
        candidates: Optional[list[str]] = None,
        top_k: int = 5,
    ) -> list[tuple[str, float]]:
        """
        将当前笔画与资料库中各字样本比对，返回 (字符, 相似度) 列表。
        candidates: 若给定，只在这些字符中匹配（用于跟读提示字）。
        """
        if not strokes:
            return []
        scores = []
        pool = candidates if candidates else [c["char"] for c in self.all_chars]
        for ch in pool:
            hx = self.char_to_hex.get(ch)
            if not hx:
                continue
            imgs = drawings.get(hx, [])
            best = 0.0
            for sample in imgs:
                if not sample:
                    continue
                sample_strokes = [
                    Stroke.from_dict(d) if isinstance(d, dict) else d for d in sample
                ]
                sim = strokes_similarity(strokes, sample_strokes)
                if sim > best:
                    best = sim
            if best > 0:
                scores.append((ch, best))
        scores.sort(key=lambda x: -x[1])
        return scores[:top_k]

    def recognize_sequence(
        self,
        stroke_segments: list[list],
        drawings: dict,
        expected: Optional[str] = None,
    ) -> tuple[str, list[str]]:
        """
        stroke_segments: 每个元素是一个字的 strokes 列表。
        返回 (识别结果串, 建议补画的字列表)。
        """
        result_chars = []
        weak = []
        for i, strokes in enumerate(stroke_segments):
            cand = None
            if expected and i < len(expected):
                cand = [expected[i]]
            ranked = self.match_single_char(strokes, drawings, candidates=cand, top_k=3)
            if ranked and ranked[0][1] >= 0.40:
                result_chars.append(ranked[0][0])
                if ranked[0][1] < 0.55:
                    weak.append(ranked[0][0])
            elif ranked:
                result_chars.append(ranked[0][0])
                weak.append(ranked[0][0])
            else:
                result_chars.append("?")
        # 全局：样本过少的字
        suggestions = self.suggest_more_drawing(drawings, limit=12)
        # 合并本次弱匹配
        for w in weak:
            if w not in suggestions and is_yi_char(w):
                suggestions.insert(0, w)
        return "".join(result_chars), suggestions[:15]

    def suggest_more_drawing(self, drawings: dict, limit: int = 15) -> list[str]:
        """
        根据样本数量给出「建议多画」的字：
        - 样本为 0 的优先（若未满 1165）
        - 样本仅 1 张的次之
        """
        zero, one, few = [], [], []
        for ch in self.all_chars:
            hx = ch["hex"]
            imgs = drawings.get(hx, [])
            nonempty = sum(1 for s in imgs if s)
            if nonempty == 0:
                zero.append(ch["char"])
            elif nonempty == 1:
                one.append(ch["char"])
            elif nonempty < 3:
                few.append(ch["char"])
        out = zero[:limit]
        if len(out) < limit:
            out += one[: limit - len(out)]
        if len(out) < limit:
            out += few[: limit - len(out)]
        return out

    def analyze_prompt_coverage(self, prompt: str, drawings: dict) -> dict:
        """分析提示语中各字的样本覆盖情况。"""
        counts = Counter()
        missing = []
        weak = []
        for ch in prompt:
            if not is_yi_char(ch):
                continue
            hx = self.char_to_hex.get(ch, "")
            imgs = drawings.get(hx, [])
            n = sum(1 for s in imgs if s)
            counts[ch] = n
            if n == 0:
                missing.append(ch)
            elif n < 2:
                weak.append(ch)
        return {"counts": dict(counts), "missing": missing, "weak": weak}
