"""轻量英文词形还原，作为模型未提供 lemma 时的保守兜底。"""

from __future__ import annotations

import re


_WORD_RE = re.compile(r"^[A-Za-z]+$")

_IRREGULAR = {
    "am": "be", "is": "be", "are": "be", "was": "be", "were": "be",
    "been": "be", "has": "have", "had": "have", "does": "do", "did": "do",
    "done": "do", "went": "go", "gone": "go", "came": "come", "ran": "run",
    "seen": "see", "took": "take", "taken": "take", "made": "make",
    "got": "get", "gotten": "get", "gave": "give", "given": "give",
    "knew": "know", "known": "know", "thought": "think", "bought": "buy",
    "brought": "bring", "taught": "teach", "caught": "catch", "found": "find",
    "felt": "feel", "left": "leave", "kept": "keep", "slept": "sleep",
    "met": "meet", "paid": "pay", "said": "say", "told": "tell",
    "sold": "sell", "stood": "stand", "wrote": "write", "written": "write",
    "spoke": "speak", "spoken": "speak", "drove": "drive", "driven": "drive",
    "broke": "break", "broken": "break", "chose": "choose", "chosen": "choose",
    "began": "begin", "begun": "begin", "drank": "drink", "drunk": "drink",
    "sang": "sing", "sung": "sing", "swam": "swim", "swum": "swim",
    "flew": "fly", "flown": "fly", "grew": "grow", "grown": "grow",
    "threw": "throw", "thrown": "throw", "wore": "wear", "worn": "wear",
    "ate": "eat", "eaten": "eat", "fell": "fall", "fallen": "fall",
    "held": "hold", "heard": "hear", "lost": "lose", "won": "win",
    "children": "child", "men": "man", "women": "woman", "people": "person",
    "teeth": "tooth", "feet": "foot", "mice": "mouse", "geese": "goose",
    "analyses": "analysis", "indices": "index", "data": "datum",
    "lying": "lie", "dying": "die", "tying": "tie",
    "movies": "movie", "cookies": "cookie",
}

_UNCHANGED = {"series", "species"}

_SILENT_E_ING = {
    "mak": "make", "tak": "take", "writ": "write", "us": "use",
    "giv": "give", "hav": "have", "mov": "move", "liv": "live",
    "creat": "create", "provid": "provide", "includ": "include",
    "requir": "require", "achiev": "achieve", "believ": "believe",
    "receiv": "receive", "becom": "become", "compar": "compare",
}

_SILENT_E_ED = {
    "lik": "like", "lov": "love", "mov": "move", "us": "use",
    "chang": "change", "creat": "create", "provid": "provide",
    "includ": "include", "requir": "require", "receiv": "receive",
}


def base_form(word: str) -> str:
    """返回常见英文变形的词典原形；不确定时保留原词。"""
    original = word.strip()
    lower = original.casefold()
    if not _WORD_RE.fullmatch(original):
        return original
    if lower in _IRREGULAR:
        return _IRREGULAR[lower]
    if lower in _UNCHANGED:
        return lower

    if len(lower) > 5 and lower.endswith("ying"):
        return lower[:-4] + "ie"
    if len(lower) > 5 and lower.endswith("ing"):
        stem = lower[:-3]
        if stem in _SILENT_E_ING:
            return _SILENT_E_ING[stem]
        if _has_doubled_final(stem):
            return stem[:-1]

    if len(lower) > 4 and lower.endswith("ied"):
        return lower[:-3] + "y"
    if len(lower) > 4 and lower.endswith("ed"):
        stem = lower[:-2]
        if stem in _SILENT_E_ED:
            return _SILENT_E_ED[stem]
        if _has_doubled_final(stem):
            return stem[:-1]

    if len(lower) > 4 and lower.endswith("ies"):
        return lower[:-3] + "y"
    if len(lower) > 4 and lower.endswith(("ches", "shes", "xes", "zes", "sses")):
        return lower[:-2]
    if (
        len(lower) > 3
        and lower.endswith("s")
        and not lower.endswith(("ss", "us", "is", "ous", "ics", "news"))
    ):
        return lower[:-1]
    return lower


def _has_doubled_final(stem: str) -> bool:
    return (
        len(stem) >= 3
        and stem[-1] == stem[-2]
        and stem[-1] in "bdgmnprt"
    )
