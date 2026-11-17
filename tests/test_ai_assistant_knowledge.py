from __future__ import annotations

import json
from score_trans.domain.parse.jianpu_text import validate_jianpu_text
from score_trans.models.common.paths import CONFIG_DIR
from score_trans.services.ai.core.prompts import build_jianpu_assistant_system_prompt


def test_assistant_knows_read_and_reviewed_write_capabilities() -> None:
    prompt = build_jianpu_assistant_system_prompt()

    for text in [
        "简谱 Agent",
        "读取当前页简谱、选区、文本版本和语法诊断",
        "不要声称自己只能给建议或不能编辑",
        "默认生成可应用的修改方案",
        "逐段接受或拒绝",
        "```jianpu 代码块",
        "```jianpu-selection 代码块",
        "不得声称修改已自动应用",
    ]:
        assert text in prompt


def test_assistant_syntax_examples_cover_advanced_rules_and_parse() -> None:
    prompt = build_jianpu_assistant_system_prompt()
    examples = json.loads(
        (CONFIG_DIR / "assistant_syntax_examples.json").read_text(encoding="utf-8")
    )

    assert len(examples) >= 6
    for name, example in examples.items():
        for required_term in example["required_prompt_terms"]:
            assert required_term in prompt, f"{name}: prompt missing {required_term}"
        diagnostics = validate_jianpu_text(
            example["score"], check_measure_durations=True
        )
        errors = [item.message for item in diagnostics if item.severity == "error"]
        assert not errors, f"{name}: {errors}"
