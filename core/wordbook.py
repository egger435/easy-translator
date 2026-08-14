"""本地单词本：JSON 持久化、去重添加、释义更新与删除。"""

from __future__ import annotations

from datetime import date
import json
import os
import random
import sys

from PySide6.QtCore import QObject, Signal


class WordbookStore(QObject):
    """按英文单词大小写不敏感去重的本地持久化存储。"""

    changed = Signal()

    def __init__(self, path: str | None = None) -> None:
        super().__init__()
        self.path = path or default_wordbook_path()
        self._entries: dict[str, dict[str, str]] = {}
        self.load()

    def load(self) -> None:
        self._entries = {}
        try:
            with open(self.path, "r", encoding="utf-8") as file:
                payload = json.load(file)
        except FileNotFoundError:
            return
        except (OSError, json.JSONDecodeError) as error:
            print(f"[wordbook] 读取失败：{error}")
            return

        items = payload.get("words", []) if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict):
                continue
            word = item.get("word", "")
            if not isinstance(word, str) or not word.strip():
                continue
            key = normalize_word(word)
            self._entries[key] = {
                "word": word.strip(),
                "meaning": str(item.get("meaning", "")).strip(),
                "added_at": str(item.get("added_at", "")),
                "selected_count": _safe_count(item.get("selected_count", 0)),
                "is_lemma": bool(item.get("is_lemma", False)),
            }

    def entries(self) -> list[dict[str, str]]:
        return sorted(
            (dict(item) for item in self._entries.values()),
            key=lambda item: (item.get("added_at", ""), item["word"].casefold()),
            reverse=True,
        )

    def contains(self, word: str) -> bool:
        return normalize_word(word) in self._entries

    def add(self, word: str, meaning: str = "", *, is_lemma: bool = False) -> bool:
        word, meaning = word.strip(), meaning.strip()
        if not word:
            return False
        key = normalize_word(word)
        existing = self._entries.get(key)
        if existing:
            changed = bool(meaning and meaning != existing.get("meaning"))
            if meaning:
                existing["meaning"] = meaning
            if is_lemma and not existing.get("is_lemma"):
                existing["is_lemma"] = True
                changed = True
            if changed:
                self._save_and_notify()
            return changed

        self._entries[key] = {
            "word": word,
            "meaning": meaning,
            "added_at": date.today().isoformat(),
            "selected_count": 0,
            "is_lemma": is_lemma,
        }
        self._save_and_notify()
        return True

    def update_meaning(self, word: str, meaning: str) -> bool:
        key, meaning = normalize_word(word), meaning.strip()
        if key not in self._entries or not meaning:
            return False
        if self._entries[key].get("meaning") == meaning:
            return False
        self._entries[key]["meaning"] = meaning
        self._save_and_notify()
        return True

    def remove(self, words: list[str]) -> int:
        removed = 0
        for word in words:
            if self._entries.pop(normalize_word(word), None) is not None:
                removed += 1
        if removed:
            self._save_and_notify()
        return removed

    def select_for_review(
        self,
        limit: int = 10,
        rng: random.Random | None = None,
        *,
        record_selection: bool = True,
    ) -> list[dict[str, str]]:
        """按 1/(被选次数+1) 加权且不放回抽词；正式复习时记录频率。"""
        if limit <= 0 or not self._entries:
            return []
        rng = rng or random.Random()
        pool = list(self._entries.values())
        selected: list[dict[str, str]] = []
        while pool and len(selected) < limit:
            weights = [1.0 / (item["selected_count"] + 1) for item in pool]
            point = rng.random() * sum(weights)
            cumulative = 0.0
            chosen_index = len(pool) - 1
            for index, weight in enumerate(weights):
                cumulative += weight
                if point <= cumulative:
                    chosen_index = index
                    break
            selected.append(pool.pop(chosen_index))

        if record_selection:
            for item in selected:
                item["selected_count"] += 1
            self._save_and_notify()
        return [dict(item) for item in selected]

    def _save_and_notify(self) -> None:
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        temp_path = self.path + ".tmp"
        payload = {"version": 1, "words": self.entries()}
        try:
            with open(temp_path, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=False, indent=2)
            os.replace(temp_path, self.path)
        except OSError as error:
            print(f"[wordbook] 保存失败：{error}")
            try:
                os.remove(temp_path)
            except OSError:
                pass
            return
        self.changed.emit()


def normalize_word(word: str) -> str:
    return word.strip().casefold().replace("’", "'")


def _safe_count(value) -> int:
    try:
        return max(int(value), 0)
    except (TypeError, ValueError):
        return 0


def default_wordbook_path() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "wordbook.json")
