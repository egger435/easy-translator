"""程序入口。

M3 阶段：Qt 事件循环 + 热键触发 → 捕获 → 识别 → 工作线程翻译 → 气泡弹窗显示。
跨线程通信统一走队列，主线程用 QTimer 轮询，保证 UI 只在主线程更新。
"""

import os
import queue
import sys
import threading
import time

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QApplication

from core import capture
from core import config
from core import hotkey
from core import lang
from core import translator
from core.theme import apply_application_theme, get_theme
from core.popup.about import AboutWindow
from core.popup.bubble import BubblePopup
from core.popup.input import TranslationInputPopup
from core.popup.review import StartupReviewWindow
from core.popup.settings import SettingsWindow
from core.popup.wordbook import WordbookWindow
from core.resources import application_icon, set_windows_app_id
from core.startup import (
    AUTO_START_ARGUMENT,
    RESTART_ARGUMENT,
    STARTUP_ARGUMENT,
    configure_startup,
)
from core.tray import create_tray_icon
from core.wordbook import WordbookStore


def _setup_encoding() -> None:
    """统一标准输出/错误流为 UTF-8，避免 Windows 控制台中文乱码。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _launch_windows(cfg: dict, argv: list[str]) -> tuple[bool, bool]:
    """返回（是否显示开机测验，是否显示关于页）。"""
    started_by_windows = (
        AUTO_START_ARGUMENT in argv or STARTUP_ARGUMENT in argv
    )
    startup_review = (
        started_by_windows
        and cfg["auto_start"]
        and cfg["startup_review"]
        and STARTUP_ARGUMENT in argv
    )
    show_about = not started_by_windows and RESTART_ARGUMENT not in argv
    return startup_review, show_about


def main() -> int:
    _setup_encoding()
    set_windows_app_id()

    cfg = config.load()
    cfg, warnings = config.validate(cfg)
    for w in warnings:
        print(f"[警告] {w}")

    target_language = cfg["translation"]["target_language"]
    auto_difficult_words = cfg["translation"]["auto_difficult_words"]

    trigger_queue: queue.Queue = queue.Queue()
    result_queue: queue.Queue = queue.Queue()

    hk = hotkey.HotkeyManager(callback=lambda: trigger_queue.put(True), hotkey_str=cfg["hotkey"])

    # 横幅与热键启动在 QApplication 之前（QApplication 在 Windows 创建后会 detach 控制台）
    print("=" * 48)
    print("Easy Translator")
    print(f"热键: {cfg['hotkey']}  目标语言: {target_language}")
    print("请选中文字后按下热键，气泡将显示译文。")
    print("=" * 48)

    if not hk.start():
        print(f"[错误] {hk.register_error}")
        return 1

    app = QApplication(sys.argv)
    app.setApplicationName("Easy Translator")
    app.setApplicationDisplayName("Easy Translator")
    app.setWindowIcon(application_icon())
    app.setQuitOnLastWindowClosed(False)
    theme = get_theme(cfg["theme"])
    apply_application_theme(app, theme)
    configure_startup(cfg["auto_start"], cfg["startup_review"])

    translator_obj = translator.Translator(cfg["api"], cfg["translation"])
    popup = BubblePopup(theme=theme)
    input_popup = TranslationInputPopup(theme=theme)
    wordbook_store = WordbookStore()
    wordbook_window = WordbookWindow(wordbook_store, theme=theme)
    settings_window = SettingsWindow(theme=theme)
    about_window = AboutWindow(cfg["hotkey"], theme=theme)
    startup_review, show_about_on_launch = _launch_windows(cfg, sys.argv)
    review_window: StartupReviewWindow | None = None
    review_completed = True
    restart_pending = False
    translation_request_id = 0
    translation_cancel_event: threading.Event | None = None
    stream_state: dict = {
        "request_id": 0,
        "original": "",
        "pending": "",
        "text": "",
        "started": False,
        "done": None,
        "error": None,
    }

    def add_to_wordbook(word: str, meaning: str, lemma_known: bool) -> None:
        if lemma_known:
            wordbook_store.add(word, meaning, is_lemma=True)
            return

        # 普通未翻译单词直接点击 add 时，也先查询词典原形再保存。
        def work() -> None:
            try:
                result = translator_obj.translate_word(word)
                result_queue.put(("wordbook_add_ok", result.word, result.meaning))
            except translator.TranslationError as error:
                result_queue.put(("wordbook_add_fallback", word, str(error)))

        threading.Thread(target=work, daemon=True).start()

    popup.wordbook_add_requested.connect(add_to_wordbook)

    def request_word_translation(word: str, revision: int) -> None:
        """后台查询单词释义，避免模型请求阻塞悬停菜单。"""
        def work() -> None:
            try:
                result = translator_obj.translate_word(word)
                result_queue.put(
                    ("word_ok", word, result.word, result.meaning, revision)
                )
            except translator.TranslationError as e:
                result_queue.put(("word_error", word, str(e), revision))

        threading.Thread(target=work, daemon=True).start()

    popup.word_translation_requested.connect(request_word_translation)

    def start_translation(text: str, *, manual: bool = False) -> None:
        """启动翻译；手动输入始终自动检测中英方向。"""
        nonlocal translation_request_id, translation_cancel_event
        if translation_cancel_event is not None:
            translation_cancel_event.set()
        translation_cancel_event = threading.Event()
        cancel_event = translation_cancel_event
        translation_request_id += 1
        request_id = translation_request_id
        stream_state.update(
            {
                "request_id": request_id,
                "original": text,
                "pending": "",
                "text": "",
                "started": False,
                "done": None,
                "error": None,
            }
        )
        detect_target = "auto" if manual else target_language
        source, target, confident = lang.detect(text, detect_target)
        popup.set_loading(source, target)
        popup.show_near_cursor()

        def work() -> None:
            started = time.perf_counter()
            first_chunk_elapsed: float | None = None
            chunks: list[str] = []
            stream = translator_obj.stream_translate_text(
                text, target, auto_source=not confident
            )
            try:
                for chunk in stream:
                    if cancel_event.is_set():
                        return
                    if first_chunk_elapsed is None:
                        first_chunk_elapsed = time.perf_counter() - started
                    chunks.append(chunk)
                    result_queue.put(
                        (
                            "translation_chunk",
                            request_id,
                            chunk,
                            first_chunk_elapsed if len(chunks) == 1 else None,
                        )
                    )
                if cancel_event.is_set():
                    return
                translation_text = "".join(chunks)
                if not translation_text.strip():
                    raise translator.TranslationError("模型返回空内容")
                result_queue.put(
                    (
                        "translation_done",
                        request_id,
                        translation_text,
                        time.perf_counter() - started,
                        first_chunk_elapsed,
                    )
                )
            except translator.TranslationError as e:
                if cancel_event.is_set():
                    return
                result_queue.put(
                    (
                        "translation_error",
                        request_id,
                        str(e),
                        time.perf_counter() - started,
                    )
                )
            finally:
                stream.close()

        threading.Thread(target=work, daemon=True).start()

    def start_glossary_analysis(
        request_id: int, original: str, translation_text: str
    ) -> None:
        """译文显示后再分析难词，结果到达时补充高亮。"""
        def work() -> None:
            started = time.perf_counter()
            try:
                glossary = translator_obj.analyze_difficult_words(
                    original, translation_text
                )
                result_queue.put(
                    (
                        "glossary_ok",
                        request_id,
                        glossary,
                        time.perf_counter() - started,
                    )
                )
            except translator.TranslationError as error:
                result_queue.put(
                    (
                        "glossary_error",
                        request_id,
                        str(error),
                        time.perf_counter() - started,
                    )
                )

        threading.Thread(target=work, daemon=True).start()

    input_popup.submitted.connect(lambda text: start_translation(text, manual=True))

    def handle_trigger() -> None:
        """有选中文本则直接翻译，否则在光标附近显示手动输入窗口。"""
        capture_started = time.perf_counter()
        text = capture.get_selected_text()
        print(f"[timing] 文本捕获: {time.perf_counter() - capture_started:.3f}s")
        if not text or not text.strip():
            popup.close()
            input_popup.show_near_cursor()
            return
        input_popup.close()
        start_translation(text.strip())

    def handle_result() -> bool:
        """处理翻译结果（主线程）：更新气泡译文（含原文）。"""
        try:
            item = result_queue.get_nowait()
        except queue.Empty:
            return False
        if item[0] == "word_ok":
            _, word, lemma, meaning, revision = item
            popup.set_word_translation(word, lemma, meaning, revision)
            wordbook_store.update_meaning(lemma, meaning)
            return True
        if item[0] == "word_error":
            _, word, message, revision = item
            popup.set_word_translation_error(word, message, revision)
            return True
        if item[0] == "wordbook_add_ok":
            _, lemma, meaning = item
            wordbook_store.add(lemma, meaning, is_lemma=True)
            return True
        if item[0] == "wordbook_add_fallback":
            _, word, message = item
            print(f"[wordbook] 词形还原失败，按原词保存：{message}")
            wordbook_store.add(word)
            return True
        if item[0] == "translation_chunk":
            _, request_id, chunk, first_elapsed = item
            if request_id != translation_request_id:
                return True
            stream_state["pending"] += chunk
            stream_state["text"] += chunk
            if first_elapsed is not None:
                stream_state["first_elapsed"] = first_elapsed
            return True
        if item[0] == "translation_done":
            _, request_id, translation_text, elapsed, first_elapsed = item
            if request_id != translation_request_id:
                return True
            stream_state["done"] = (translation_text, elapsed, first_elapsed)
            return True
        if item[0] == "translation_error":
            _, request_id, message, elapsed = item
            if request_id != translation_request_id:
                return True
            stream_state["error"] = (message, elapsed)
            return True
        if item[0] == "glossary_ok":
            _, request_id, glossary, elapsed = item
            if request_id != translation_request_id:
                return True
            print(
                f"[timing] 难词 #{request_id}: {elapsed:.3f}s "
                f"({len(glossary.difficult_words)} 个)"
            )
            popup.set_difficult_words(
                glossary.difficult_words, glossary.word_lemmas
            )
            return True
        if item[0] == "glossary_error":
            _, request_id, message, elapsed = item
            if request_id == translation_request_id:
                print(
                    f"[timing] 难词 #{request_id} 失败: {elapsed:.3f}s · {message}"
                )
            return True
        return True

    def flush_stream_update() -> None:
        """每个 UI 轮询周期最多重排一次流式译文。"""
        if stream_state["request_id"] != translation_request_id:
            return
        pending = stream_state["pending"]
        if pending:
            if not stream_state["started"]:
                popup.begin_stream(stream_state["original"])
                stream_state["started"] = True
                if not popup.isVisible():
                    popup.show_near_cursor()
            popup.append_stream_text(pending)
            stream_state["pending"] = ""

        done = stream_state["done"]
        if done is not None:
            translation_text, elapsed, first_elapsed = done
            if not stream_state["started"]:
                popup.begin_stream(stream_state["original"])
                popup.append_stream_text(translation_text)
                stream_state["started"] = True
            popup.finish_stream()
            first_text = (
                f"，首段 {first_elapsed:.3f}s" if first_elapsed is not None else ""
            )
            print(
                f"[timing] 译文 #{translation_request_id}: {elapsed:.3f}s"
                f"{first_text} ({len(stream_state['original'])} 字符)"
            )
            stream_state["done"] = None
            if auto_difficult_words:
                start_glossary_analysis(
                    translation_request_id,
                    stream_state["original"],
                    translation_text,
                )

        error = stream_state["error"]
        if error is not None:
            message, elapsed = error
            print(f"[timing] 译文 #{translation_request_id} 失败: {elapsed:.3f}s")
            if stream_state["started"] and stream_state["text"].strip():
                popup.finish_stream(interrupted=True)
            else:
                popup.set_content(f"翻译失败：{message}")
            if not popup.isVisible():
                popup.show_near_cursor()
            stream_state["error"] = None

    def poll() -> None:
        """QTimer 周期回调：依次处理热键触发与翻译结果。"""
        try:
            while True:
                trigger_queue.get_nowait()
                handle_trigger()
        except queue.Empty:
            pass
        # 一次清空当前批次，避免多个单词查询结果排在译文前面。
        for _ in range(100):
            if not handle_result():
                break
        flush_stream_update()

    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(50)

    def restart_application() -> None:
        """释放当前实例资源后，以相同入口启动新实例。"""
        nonlocal restart_pending
        if not review_completed:
            return

        hk.stop()
        tray.hide()
        transient_args = {
            AUTO_START_ARGUMENT,
            STARTUP_ARGUMENT,
            RESTART_ARGUMENT,
        }
        extra_args = [arg for arg in sys.argv[1:] if arg not in transient_args]
        extra_args.append(RESTART_ARGUMENT)
        if getattr(sys, "frozen", False):
            program = sys.executable
            arguments = extra_args
            working_directory = os.path.dirname(sys.executable)
        else:
            main_path = os.path.abspath(__file__)
            program = sys.executable
            arguments = [main_path, *extra_args]
            working_directory = os.path.dirname(main_path)

        started, _ = QProcess.startDetached(
            program, arguments, working_directory
        )
        if started:
            app.quit()
            return

        restart_pending = False
        tray.show()
        hk.start()
        settings_window.show_window()
        settings_window.set_status("配置已保存 · 自动重启失败")

    def request_restart() -> None:
        nonlocal restart_pending
        if restart_pending:
            return
        restart_pending = True
        if not review_completed:
            settings_window.set_status("已保存 · 测验完成后应用")
            return
        QTimer.singleShot(120, restart_application)

    def show_word_review(*, record_selection: bool = True) -> None:
        """启动开机单词测验。"""
        nonlocal review_window, review_completed
        if review_window is not None and not review_completed:
            review_window.show_review()
            return

        entries = wordbook_store.select_for_review(
            10, record_selection=record_selection
        )
        if not entries:
            tray.showMessage("无法开始单词测验", "单词表中还没有单词。")
            return

        review_completed = False
        review_window = StartupReviewWindow(entries, theme=theme)

        def mark_review_completed() -> None:
            nonlocal review_completed
            review_completed = True
            if restart_pending:
                settings_window.set_status("已保存 · 正在应用")
                QTimer.singleShot(120, restart_application)

        review_window.completed.connect(mark_review_completed)
        review_window.show_review()

    def request_quit() -> None:
        if not review_completed and review_window:
            review_window.show_review()
            return
        app.quit()

    tray = create_tray_icon(
        wordbook_window.show_window,
        settings_window.show_window,
        about_window.show_window,
        request_quit,
        theme=theme,
    )
    settings_window.restart_requested.connect(request_restart)
    if startup_review:
        QTimer.singleShot(0, lambda: show_word_review(record_selection=True))
    elif show_about_on_launch:
        QTimer.singleShot(0, about_window.show_window)

    try:
        app.exec()
    finally:
        tray.hide()
        hk.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
