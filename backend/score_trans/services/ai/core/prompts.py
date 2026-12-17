from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

from ....config import CONFIG_DIR
from ....domain.notation.constants import DYNAMICS
from ....domain.notation.jianpu_tokens import DURATION_PREFIXES
from ....domain.notation.mark_catalog import PERFORMANCE_MARKS, PerformanceMark
from ....models.common.errors import AITranscriptionError
from ..product_help import product_help

_PROMPT_CONFIG: dict[str, str] | None = None
_PROFILE_NAMES = {"erhu": "二胡", "ruan": "阮", "guzheng": "古筝"}
_DYNAMIC_NAMES = {
    "p": "弱（piano）",
    "pp": "很弱（pianissimo）",
    "ppp": "极弱（pianississimo）",
    "pppp": "极弱（pianissississimo）",
    "mp": "中弱（mezzo-piano）",
    "mf": "中强（mezzo-forte）",
    "f": "强（forte）",
    "ff": "很强（fortissimo）",
    "fff": "极强（fortississimo）",
    "ffff": "极强（fortissississimo）",
    "fp": "强后弱（fortepiano）",
    "sf": "突强（sforzando）",
    "sfz": "突强（sforzando）",
    "sfp": "突强后弱（sforzando-piano）",
    "fz": "强调（forzando）",
    "rfz": "加强（rinforzando）",
}


def _performance_mark_definition(mark: PerformanceMark) -> str:
    names = [
        f"{_PROFILE_NAMES[profile]}：{label}" if profile != "general" else label
        for profile, label in mark.labels
    ]
    details = [mark.description]
    if mark.syntax:
        details.append(f"写法 {mark.syntax}。")
    if mark.target == "chord":
        details.append("写在和弦前。")
    if mark.measure_scope:
        details.append(f"支持小节级 (^{mark.token})。")
    return f"^{mark.token}＝{' / '.join(names)}。{' '.join(details)}"


def _dynamic_definition(dynamic: str) -> str:
    name = _DYNAMIC_NAMES.get(dynamic)
    return f"\\{dynamic}＝{name}" if name else f"\\{dynamic}"


_SYMBOL_DEFINITIONS = {
    **{
        f"^{mark.token}": _performance_mark_definition(mark)
        for mark in PERFORMANCE_MARKS
    },
    **{f"\\{dynamic}": _dynamic_definition(dynamic) for dynamic in DYNAMICS},
    "^rl": "^rl＝长颤音起点。",
    "^re": "^re＝长颤音停止点。",
    "^q{": "^q{…}＝前倚音，写在主音前，可与 ^h{…} 同时附着于同一主音。^q{1,} 为低八度 1，^q{1,,2} 为低八度 1 接 2。",
    "^h{": "^h{…}＝后倚音，写在主音前，可与 ^q{…} 同时附着于同一主音。^h{5,} 为低八度 5。",
    "{.}": "{.}＝跳房子带右竖钩结束，紧跟小节线。",
    "{~.}": "{~.}＝跳房子开口结束，紧跟小节线。",
    "// @part": "// @part＝分谱标记，分谱号每页从 1 开始连续递增。可在名称后加 group=2，组号全曲共享，正数组号递增且允许跳号，同组相邻，0 独立。",
    "// @page": "// @page＝分页标记，页号从 1 开始连续递增，名称可选。",
}
_SYMBOL_PATTERN = re.compile(
    "(?:"
    + "|".join(
        re.escape(token) for token in sorted(_SYMBOL_DEFINITIONS, key=len, reverse=True)
    )
    + r")(?=$|[^A-Za-z']|(?:[whqs]|d+)?(?:tq[fs]|q[fs]|bb|[xnb#♮])?[0-7])"
)


def _load_prompt_config() -> dict[str, str]:
    global _PROMPT_CONFIG
    if _PROMPT_CONFIG is not None:
        return _PROMPT_CONFIG

    # 优先查找用户自定义位置（CONFIG_DIR 旁），再查找 PyInstaller 打包位置
    candidates = [CONFIG_DIR / "ai_prompt.yaml"]
    if getattr(sys, "frozen", False):
        # PyInstaller 把 datas 放在 _internal/score_trans/config/
        bundled = (
            Path(sys.executable).resolve().parent
            / "_internal"
            / "score_trans"
            / "config"
            / "ai_prompt.yaml"
        )
        candidates.insert(0, bundled)

    config_path = None
    for p in candidates:
        if p.is_file():
            config_path = p
            break

    if config_path:
        with open(config_path, encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
        if loaded is None:
            _PROMPT_CONFIG = {}
        elif not isinstance(loaded, dict):
            raise AITranscriptionError(
                f"{config_path} 顶层必须是 YAML 映射，当前为 {type(loaded).__name__}。"
            )
        else:
            invalid = [
                key
                for key, value in loaded.items()
                if not isinstance(key, str) or not isinstance(value, str)
            ]
            if invalid:
                raise AITranscriptionError(
                    f"{config_path} 的所有字段名和值都必须是字符串：{invalid}"
                )
            _PROMPT_CONFIG = dict(loaded)
    else:
        _PROMPT_CONFIG = {}
    return _PROMPT_CONFIG


def _cfg_value(cfg: dict[str, str], key: str) -> str:
    if key in cfg:
        return cfg[key]
    raise AITranscriptionError(
        f"ai_prompt.yaml 缺少必填字段 '{key}'。"
        f"请在 {CONFIG_DIR / 'ai_prompt.yaml'} 中配置。"
    )


def measure_review_prompt(fields: dict[str, str]) -> str:
    template = _cfg_value(_load_prompt_config(), "measure_review")
    return re.sub(r"\{\{([A-Z]+)\}\}", lambda match: fields[match[1]], template)


def persisted_ai_settings() -> dict[str, str]:
    try:
        from score_trans.services.settings.settings_service import SettingsService

        return SettingsService().get_all()
    except Exception:
        return {}


def build_jianpu_prompt(
    *,
    target_key: str,
    title: str | None,
    page_index: int,
    extra_prompt: str | None,
    compact: bool = False,
) -> str:
    cfg = _load_prompt_config()
    template = _cfg_value(cfg, "prompt_template")
    title_hint = (
        cfg.get("title_hint_template", "用户给定标题：{title}\n").format(title=title)
        if title
        else ""
    )
    extra = ""
    if extra_prompt and extra_prompt.strip():
        extra = cfg.get(
            "extra_prompt_template", "\n额外要求：\n{extra_prompt}\n"
        ).format(extra_prompt=extra_prompt.strip())
    syntax_rules = _cfg_value(cfg, "syntax_rules")
    transcription_rules = _cfg_value(cfg, "transcription_rules")
    hard_constraints = cfg.get("hard_constraints", "")
    json_schema = _cfg_value(cfg, "json_schema")
    if compact:
        # 紧凑模式：截断重试时只要求核心字段，减少输出 token 占用。
        json_schema = cfg.get("compact_json_schema", json_schema)
    return template.format(
        page_index=page_index + 1,
        title_hint=title_hint,
        target_key=target_key,
        syntax_rules=syntax_rules,
        transcription_rules=transcription_rules,
        hard_constraints=hard_constraints,
        json_schema=json_schema,
        extra=extra,
    )


def build_jianpu_assistant_system_prompt(
    question_context: str = "",
    *,
    question: str | None = None,
    prior_questions: tuple[str, ...] = (),
) -> str:
    cfg = _load_prompt_config()
    template = _cfg_value(cfg, "assistant_prompt_template")
    syntax_rules = _cfg_value(cfg, "assistant_syntax_rules")
    dynamics = "\n".join(f"- {_dynamic_definition(mark)}" for mark in sorted(DYNAMICS))
    durations = "、".join(
        f"{prefix}={duration}" for prefix, duration in DURATION_PREFIXES.items()
    )
    prompt = template.format(
        software_help=product_help(
            question_context if question is None else question, prior_questions
        ),
        syntax_rules=syntax_rules,
        dynamics=dynamics,
        durations=durations,
        performance_marks="\n".join(
            f"- {_performance_mark_definition(mark)}" for mark in PERFORMANCE_MARKS
        ),
    )
    tokens = dict.fromkeys(_SYMBOL_PATTERN.findall(question_context))
    if tokens:
        facts = "\n".join(f"- {_SYMBOL_DEFINITIONS[token]}" for token in tokens)
        prompt += (
            "\n【本轮程序查证】\n"
            "以下词条对应本轮问题或所附谱面。解释这些记号时逐字使用词条中的标准名称，"
            "以这份词条为准纠正历史回答中的错误。解释多个记号时，先简明列出所有相关记号和名称，"
            "有需要再补充说明。保留语法正确的记号。\n"
            f"{facts}\n"
        )
    return prompt
