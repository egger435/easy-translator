"""配置管理：加载、默认值、校验、模板生成。

职责（对应《设计文档.md》P0 阶段）：
- 首次运行生成带默认值的 config.json
- 读取并深合并用户配置与默认值
- 校验关键字段合法性，非法值回退默认并给出警告
- 提供脱敏后的配置摘要（不泄露 api_key）
"""

from __future__ import annotations

import copy
import json
import os
import sys

# 默认配置（与《设计文档.md》第 5 节一致）
DEFAULT_CONFIG: dict = {
    "hotkey": "ctrl+alt+t",
    "theme": "dark",
    "auto_start": True,
    "startup_review": True,
    "api": {
        "base_url": "https://api.deepseek.com",
        "api_key": "",
        "model": "deepseek-chat",
        "timeout": 10,
    },
    "translation": {
        "target_language": "auto",
        "auto_difficult_words": True,
        "system_prompt": (
            "你是一名专业翻译，请将用户输入准确翻译为目标语言，"
            "只输出译文，不要任何解释或额外内容。"
        ),
    },
}


def default_config_path() -> str:
    """返回默认配置文件路径（项目根目录下的 config.json）。

    - 源码运行时：core/config.py 的上一级目录。
    - PyInstaller 打包后：可执行文件所在目录。
    """
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "config.json")
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "config.json")


def _deep_merge(default: dict, override: dict) -> dict:
    """递归合并：override 覆盖 default，default 中缺失的键补默认值。"""
    merged = copy.deepcopy(default)
    for key, value in (override or {}).items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _save_default(path: str, cfg: dict) -> None:
    """将默认配置写入文件（带缩进、保留中文）。"""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"[config] 写入默认配置失败：{e}")


def save(cfg: dict, path: str | None = None) -> bool:
    """以 UTF-8 原子写入配置文件。"""
    path = path or default_config_path()
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    temp_path = path + ".tmp"
    try:
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(cfg, file, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
        return True
    except OSError as error:
        print(f"[config] 保存失败：{error}")
        try:
            os.remove(temp_path)
        except OSError:
            pass
        return False


def load(path: str | None = None) -> dict:
    """加载配置。

    - 文件不存在：生成默认模板并返回默认配置。
    - 文件存在：读取并与默认值深合并（缺字段补默认）。
    - 解析失败：返回默认配置。
    """
    path = path or default_config_path()
    if not os.path.exists(path):
        _save_default(path, DEFAULT_CONFIG)
        print(f"[config] 未找到配置文件，已生成默认模板：{path}")
        return copy.deepcopy(DEFAULT_CONFIG)

    try:
        with open(path, "r", encoding="utf-8") as f:
            user_cfg = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(f"[config] 配置文件解析失败（{e}），使用默认配置")
        return copy.deepcopy(DEFAULT_CONFIG)

    if not isinstance(user_cfg, dict):
        print("[config] 配置文件根节点应为对象，使用默认配置")
        return copy.deepcopy(DEFAULT_CONFIG)

    return _deep_merge(DEFAULT_CONFIG, user_cfg)


def validate(cfg: dict) -> tuple[dict, list[str]]:
    """校验关键字段，返回（修正后的配置, 警告列表）。非法值回退默认。"""
    warnings: list[str] = []
    cfg = copy.deepcopy(cfg)

    # hotkey：非空字符串
    hotkey = cfg.get("hotkey")
    if not isinstance(hotkey, str) or not hotkey.strip():
        warnings.append("hotkey 非法，回退默认 'ctrl+alt+t'")
        cfg["hotkey"] = DEFAULT_CONFIG["hotkey"]

    theme = cfg.get("theme")
    if not isinstance(theme, str) or theme.casefold() not in {"dark", "light"}:
        warnings.append("theme 应为 dark/light，回退默认 'dark'")
        cfg["theme"] = DEFAULT_CONFIG["theme"]
    else:
        cfg["theme"] = theme.casefold()

    auto_start = cfg.get("auto_start")
    if not isinstance(auto_start, bool):
        warnings.append("auto_start 应为 true/false，回退默认开启")
        cfg["auto_start"] = DEFAULT_CONFIG["auto_start"]

    startup_review = cfg.get("startup_review")
    if not isinstance(startup_review, bool):
        warnings.append("startup_review 应为 true/false，回退默认开启")
        cfg["startup_review"] = DEFAULT_CONFIG["startup_review"]

    # api.base_url：http/https 开头
    base_url = cfg.get("api", {}).get("base_url", "")
    if not (isinstance(base_url, str) and base_url.startswith(("http://", "https://"))):
        warnings.append(f"api.base_url 非法（{base_url!r}），回退默认")
        cfg["api"]["base_url"] = DEFAULT_CONFIG["api"]["base_url"]

    # api.timeout：正数
    timeout = cfg.get("api", {}).get("timeout")
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        warnings.append("api.timeout 应为正数，回退默认 10")
        cfg["api"]["timeout"] = DEFAULT_CONFIG["api"]["timeout"]

    # api.api_key：为空则提示
    if not cfg.get("api", {}).get("api_key", "").strip():
        warnings.append("api.api_key 为空，请在 config.json 中填写你的 API Key")

    model = cfg.get("api", {}).get("model", "")
    if not isinstance(model, str) or not model.strip():
        warnings.append("api.model 非法，回退默认模型")
        cfg["api"]["model"] = DEFAULT_CONFIG["api"]["model"]

    # translation.target_language：非空字符串（auto 或具体语言）
    lang = cfg.get("translation", {}).get("target_language", "auto")
    if not isinstance(lang, str) or not lang.strip():
        warnings.append("translation.target_language 非法，回退 'auto'")
        cfg["translation"]["target_language"] = "auto"

    auto_difficult_words = cfg.get("translation", {}).get(
        "auto_difficult_words"
    )
    if not isinstance(auto_difficult_words, bool):
        warnings.append(
            "translation.auto_difficult_words 应为 true/false，回退默认开启"
        )
        cfg["translation"]["auto_difficult_words"] = DEFAULT_CONFIG[
            "translation"
        ]["auto_difficult_words"]

    prompt = cfg.get("translation", {}).get("system_prompt", "")
    if not isinstance(prompt, str) or not prompt.strip():
        warnings.append("translation.system_prompt 非法，回退默认提示词")
        cfg["translation"]["system_prompt"] = DEFAULT_CONFIG["translation"][
            "system_prompt"
        ]

    return cfg, warnings


def mask_key(key: str) -> str:
    """脱敏 api_key，只保留前 4 位与后 4 位。"""
    if not key:
        return "(空)"
    if len(key) <= 8:
        return key[0] + "***"
    return f"{key[:4]}...{key[-4:]}"


def summarize(cfg: dict) -> str:
    """生成配置摘要（api_key 脱敏）。"""
    api = cfg.get("api", {})
    tr = cfg.get("translation", {})
    lines = [
        f"热键: {cfg.get('hotkey')}",
        f"主题: {cfg.get('theme')}",
        f"自启动: {'开启' if cfg.get('auto_start') else '关闭'}",
        f"开机自测: {'开启' if cfg.get('startup_review') else '关闭'}",
        f"API: {api.get('base_url')} / 模型 {api.get('model')} / key {mask_key(api.get('api_key', ''))}",
        f"目标语言: {tr.get('target_language')}",
        f"自动难词: {'开启' if tr.get('auto_difficult_words') else '关闭'}",
    ]
    return "\n".join(lines)
