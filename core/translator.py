"""LLM 翻译：OpenAI 兼容接口封装。

通过 base_url + api_key + model 切换任意 OpenAI 兼容服务。
翻译请求在工作线程中调用，避免阻塞主流程。
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass, field
import json
import re
import threading
import time

from openai import OpenAI


class TranslationError(Exception):
    """翻译失败。"""


@dataclass(frozen=True)
class TranslationResult:
    """一次模型请求返回的完整译文及精选难词释义。"""

    translation: str
    difficult_words: dict[str, str] = field(default_factory=dict)
    word_lemmas: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class WordTranslationResult:
    """单词的词典原形与中文释义。"""

    word: str
    meaning: str


@dataclass(frozen=True)
class GlossaryResult:
    """后台难词分析结果。"""

    difficult_words: dict[str, str] = field(default_factory=dict)
    word_lemmas: dict[str, str] = field(default_factory=dict)


class Translator:
    """调用 OpenAI 兼容 API 进行翻译。"""

    def __init__(self, api_cfg: dict, translation_cfg: dict):
        self._base_url = api_cfg.get("base_url", "")
        self._api_key = api_cfg.get("api_key", "")
        self._model = api_cfg.get("model", "")
        self._timeout = api_cfg.get("timeout", 15)
        self._system_prompt = translation_cfg.get("system_prompt", "")
        # api_key 用占位避免 openai 初始化报错，实际调用前再校验是否已配置
        self._client = OpenAI(
            base_url=self._base_url,
            api_key=self._api_key or "sk-empty",
            timeout=self._timeout,
            # 只在业务层重试，避免 SDK 重试与外层重试相乘。
            max_retries=0,
        )
        self._word_cache: OrderedDict[str, WordTranslationResult] = OrderedDict()
        self._word_cache_lock = threading.Lock()
        self._word_cache_limit = 256

    def translate_text(
        self,
        text: str,
        target_language: str,
        auto_source: bool = False,
        retries: int = 1,
    ) -> str:
        """快速翻译正文；不等待难词分析。"""
        if not self._api_key:
            raise TranslationError("api_key 未配置，请在 config.json 中填写")

        last_err: Exception | None = None
        for attempt in range(retries + 1):
            try:
                return self._do_translate_text(text, target_language, auto_source)
            except TranslationError:
                raise
            except Exception as error:
                last_err = error
                if attempt < retries:
                    time.sleep(0.25 * (attempt + 1))
        raise TranslationError(f"调用失败: {last_err}")

    def stream_translate_text(
        self,
        text: str,
        target_language: str,
        auto_source: bool = False,
        retries: int = 1,
    ) -> Iterator[str]:
        """逐段返回译文；服务不支持流式参数时自动回退为普通请求。"""
        if not self._api_key:
            raise TranslationError("api_key 未配置，请在 config.json 中填写")

        last_error: Exception | None = None
        for attempt in range(retries + 1):
            emitted = False
            try:
                for content in self._do_stream_translate_text(
                    text, target_language, auto_source
                ):
                    emitted = True
                    yield content
                return
            except Exception as error:
                last_error = error
                if emitted:
                    raise TranslationError(f"流式输出中断: {error}") from error
                if _is_stream_unsupported(error):
                    yield self.translate_text(
                        text, target_language, auto_source, retries=0
                    )
                    return
                if attempt < retries:
                    time.sleep(0.25 * (attempt + 1))
        raise TranslationError(f"调用失败: {last_error}")

    def analyze_difficult_words(
        self, source_text: str, translation: str, retries: int = 1
    ) -> GlossaryResult:
        """在译文已经显示后，单独分析少量难词。"""
        if not self._api_key:
            raise TranslationError("api_key 未配置，请在 config.json 中填写")

        last_err: Exception | None = None
        for attempt in range(retries + 1):
            try:
                return self._do_analyze_difficult_words(source_text, translation)
            except TranslationError:
                raise
            except Exception as error:
                last_err = error
                if attempt < retries:
                    time.sleep(0.25 * (attempt + 1))
        raise TranslationError(f"难词分析失败: {last_err}")

    def translate(
        self,
        text: str,
        target_language: str,
        auto_source: bool = False,
        retries: int = 1,
    ) -> TranslationResult:
        """翻译文本，返回译文和模型挑选的少量难词。

        auto_source=True 时让模型自行判断主要语言并翻译为相反语言（低置信度兜底）。
        """
        if not self._api_key:
            raise TranslationError("api_key 未配置，请在 config.json 中填写")

        last_err: Exception | None = None
        for attempt in range(retries + 1):
            try:
                return self._do_translate(text, target_language, auto_source)
            except TranslationError:
                raise
            except Exception as e:
                last_err = e
                if attempt < retries:
                    time.sleep(0.25 * (attempt + 1))
        raise TranslationError(f"调用失败: {last_err}")

    def translate_word(self, word: str, retries: int = 1) -> WordTranslationResult:
        """查询英文单词的词典原形和简洁中文释义。"""
        if not self._api_key:
            raise TranslationError("api_key 未配置，请在 config.json 中填写")
        if not _ENGLISH_TERM_RE.fullmatch(word.strip()):
            raise TranslationError("不是有效的英文单词")

        cache_key = word.strip().casefold().replace("’", "'")
        with self._word_cache_lock:
            cached = self._word_cache.get(cache_key)
            if cached is not None:
                self._word_cache.move_to_end(cache_key)
                return cached

        last_err: Exception | None = None
        for attempt in range(retries + 1):
            try:
                resp = self._client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "你是一名简明的英汉词典。将输入词还原为词典原形，并给出最常用的"
                                "中文释义。只输出合法 JSON，不要 Markdown 或额外说明，格式为："
                                '{"word":"词典原形","meaning":"词性及不超过三个常用中文义项"}'
                            ),
                        },
                        {"role": "user", "content": word.strip()},
                    ],
                    temperature=0.2,
                )
                content = resp.choices[0].message.content
                if not content or not content.strip():
                    raise TranslationError("模型返回空内容")
                result = _parse_word_translation(content, word)
                with self._word_cache_lock:
                    self._word_cache[cache_key] = result
                    self._word_cache[result.word.casefold()] = result
                    self._word_cache.move_to_end(cache_key)
                    while len(self._word_cache) > self._word_cache_limit:
                        self._word_cache.popitem(last=False)
                return result
            except TranslationError:
                raise
            except Exception as e:
                last_err = e
                if attempt < retries:
                    time.sleep(0.25 * (attempt + 1))
        raise TranslationError(f"调用失败: {last_err}")

    def _do_translate_text(
        self, text: str, target_language: str, auto_source: bool
    ) -> str:
        response = self._client.chat.completions.create(
            model=self._model,
            messages=self._translation_messages(text, target_language, auto_source),
            temperature=0.2,
        )
        content = response.choices[0].message.content
        if not content or not content.strip():
            raise TranslationError("模型返回空内容")
        return content.strip()

    def _do_stream_translate_text(
        self, text: str, target_language: str, auto_source: bool
    ) -> Iterator[str]:
        stream = self._client.chat.completions.create(
            model=self._model,
            messages=self._translation_messages(text, target_language, auto_source),
            temperature=0.2,
            stream=True,
        )
        received = False
        try:
            for chunk in stream:
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                delta = getattr(choices[0], "delta", None)
                content = getattr(delta, "content", None)
                if isinstance(content, str) and content:
                    received = True
                    yield content
        finally:
            close = getattr(stream, "close", None)
            if callable(close):
                close()
        if not received:
            raise RuntimeError("模型未返回流式文本")

    def _translation_messages(
        self, text: str, target_language: str, auto_source: bool
    ) -> list[dict[str, str]]:
        if auto_source:
            instruction = (
                "判断文本的主要语言：中文翻译为英文，英文翻译为中文。"
            )
        else:
            instruction = f"将文本翻译为目标语言：{target_language}。"
        return [
            {
                "role": "system",
                "content": self._system_prompt
                + "\n只输出完整译文，不要 JSON、Markdown 或解释。",
            },
            {"role": "user", "content": f"{instruction}\n\n原文：\n{text}"},
        ]

    def _do_analyze_difficult_words(
        self, source_text: str, translation: str
    ) -> GlossaryResult:
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "你负责从双语文本中筛选少量确实影响理解的英文难词。"
                        "只输出合法 JSON，不要 Markdown 或解释。"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "不要收录常见基础词，不要为了凑数收录；没有难词时返回空数组。"
                        "word 必须是下方文本中原样出现的单个英文词，lemma 是其小写词典原形。"
                        "格式：{\"difficult_words\":[{\"word\":\"appearing\","
                        "\"lemma\":\"appear\",\"meaning\":\"中文释义\"}]}\n\n"
                        f"原文：\n{source_text}\n\n译文：\n{translation}"
                    ),
                },
            ],
            temperature=0.1,
        )
        content = response.choices[0].message.content
        if not content or not content.strip():
            raise TranslationError("难词分析返回空内容")
        return _parse_glossary_result(
            content, searchable_text=f"{source_text}\n{translation}"
        )

    def _do_translate(
        self, text: str, target_language: str, auto_source: bool
    ) -> TranslationResult:
        if auto_source:
            translation_instruction = (
                "请判断以下文本的主要语言：若主要为中文则翻译为英文，"
                "若主要为英文则翻译为中文。"
            )
        else:
            translation_instruction = f"将原文翻译为目标语言：{target_language}。"

        user_content = (
            f"{translation_instruction}\n"
            "完成翻译后，从原文或译文中的英文内容挑选少量、确实可能影响理解的较难单词，"
            "给出简洁中文释义。不要收录常见基础词，不要为了凑数收录单词；短句或没有难词时返回空数组。"
            "每个 word 必须是文本中原样出现的单个英文词（允许撇号或连字符），不要返回词组。"
            "每个 lemma 必须是对应 word 的小写词典原形。"
            "只返回合法 JSON，不要 Markdown 代码块或其他文字，格式必须为：\n"
            '{"translation":"完整译文","difficult_words":['
            '{"word":"appearing","lemma":"appear","meaning":"中文释义"}]}\n\n'
            f"原文：\n{text}"
        )

        structured_system_prompt = (
            self._system_prompt
            + "\n本次输出必须遵循用户要求的 JSON 结构；JSON 中的 translation 字段即译文。"
        )

        resp = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": structured_system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=0.3,
        )
        content = resp.choices[0].message.content
        if not content:
            raise TranslationError("模型返回空内容")
        return _parse_translation_result(content, source_text=text)


_ENGLISH_TERM_RE = re.compile(
    r"^[A-Za-z]+(?:['’][A-Za-z]+)*(?:-[A-Za-z]+(?:['’][A-Za-z]+)*)*$"
)


def _is_stream_unsupported(error: Exception) -> bool:
    message = str(error).casefold()
    return "stream" in message and any(
        marker in message
        for marker in ("unsupported", "not support", "invalid", "unknown")
    )


def _parse_glossary_result(content: str, searchable_text: str) -> GlossaryResult:
    """解析独立难词请求，并过滤掉双语文本中不存在的词。"""
    candidate = content.strip()
    if candidate.startswith("```"):
        candidate = re.sub(
            r"^```(?:json)?\s*", "", candidate, flags=re.IGNORECASE
        )
        candidate = re.sub(r"\s*```$", "", candidate)
    try:
        payload = json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        start, end = candidate.find("{"), candidate.rfind("}")
        if start < 0 or end <= start:
            return GlossaryResult()
        try:
            payload = json.loads(candidate[start : end + 1])
        except (json.JSONDecodeError, TypeError):
            return GlossaryResult()
    if not isinstance(payload, dict):
        return GlossaryResult()

    glossary: dict[str, str] = {}
    lemmas: dict[str, str] = {}
    normalized_text = searchable_text.casefold().replace("’", "'")
    items = payload.get("difficult_words", [])
    if not isinstance(items, list):
        return GlossaryResult()
    for item in items:
        if not isinstance(item, dict):
            continue
        word = item.get("word")
        meaning = item.get("meaning")
        lemma = item.get("lemma", word)
        if not isinstance(word, str) or not isinstance(meaning, str):
            continue
        word, meaning = word.strip(), meaning.strip()
        if not word or not meaning or not _ENGLISH_TERM_RE.fullmatch(word):
            continue
        key = word.casefold().replace("’", "'")
        if not re.search(
            rf"(?<![A-Za-z0-9_]){re.escape(key)}(?![A-Za-z0-9_])",
            normalized_text,
        ):
            continue
        glossary.setdefault(key, meaning)
        if isinstance(lemma, str) and _ENGLISH_TERM_RE.fullmatch(lemma.strip()):
            lemmas.setdefault(key, lemma.strip().casefold().replace("’", "'"))
    return GlossaryResult(glossary, lemmas)


def _parse_translation_result(
    content: str, source_text: str | None = None
) -> TranslationResult:
    """解析结构化响应；格式异常时把原响应作为译文安全降级。"""
    raw = content.strip()
    candidate = raw
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*", "", candidate, flags=re.IGNORECASE)
        candidate = re.sub(r"\s*```$", "", candidate)

    try:
        payload = json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        start, end = candidate.find("{"), candidate.rfind("}")
        if start >= 0 and end > start:
            try:
                payload = json.loads(candidate[start : end + 1])
            except (json.JSONDecodeError, TypeError):
                return TranslationResult(raw)
        else:
            return TranslationResult(raw)

    if not isinstance(payload, dict):
        return TranslationResult(raw)
    translation = payload.get("translation")
    if not isinstance(translation, str) or not translation.strip():
        return TranslationResult(raw)

    glossary: dict[str, str] = {}
    lemmas: dict[str, str] = {}
    items = payload.get("difficult_words", [])
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            word = item.get("word")
            meaning = item.get("meaning")
            lemma = item.get("lemma", word)
            if not isinstance(word, str) or not isinstance(meaning, str):
                continue
            word, meaning = word.strip(), meaning.strip()
            if word and meaning and _ENGLISH_TERM_RE.fullmatch(word):
                key = word.casefold().replace("’", "'")
                glossary.setdefault(key, meaning)
                if isinstance(lemma, str) and _ENGLISH_TERM_RE.fullmatch(lemma.strip()):
                    lemmas.setdefault(key, lemma.strip().casefold().replace("’", "'"))

    if source_text is not None:
        searchable_text = f"{translation}\n{source_text}".casefold().replace("’", "'")
        glossary = {
            word: meaning
            for word, meaning in glossary.items()
            if re.search(
                rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])",
                searchable_text,
            )
        }
        lemmas = {word: lemma for word, lemma in lemmas.items() if word in glossary}
    return TranslationResult(translation.strip(), glossary, lemmas)


def _parse_word_translation(content: str, fallback_word: str) -> WordTranslationResult:
    """解析词典 JSON；旧服务返回纯文本时安全保留原词。"""
    raw = content.strip()
    candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    try:
        payload = json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        return WordTranslationResult(fallback_word.strip(), raw)
    if not isinstance(payload, dict):
        return WordTranslationResult(fallback_word.strip(), raw)
    lemma = payload.get("word", fallback_word)
    meaning = payload.get("meaning", raw)
    if not isinstance(lemma, str) or not _ENGLISH_TERM_RE.fullmatch(lemma.strip()):
        lemma = fallback_word
    if not isinstance(meaning, str) or not meaning.strip():
        meaning = raw
    return WordTranslationResult(lemma.strip().casefold(), meaning.strip())
