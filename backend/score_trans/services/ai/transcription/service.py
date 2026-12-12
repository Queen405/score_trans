from __future__ import annotations

from pathlib import Path

from ....config.settings import AI_API_KEY, AI_PROVIDER
from ....domain.performance_marks import instrument_prompt
from ....models.common.errors import AITranscriptionError
from ....models.common.messages import LocalizedMessage, msg
from ....models.common.types import (
    AccidentalMode,
    InstrumentProfile,
    normalize_instrument_profile,
)
from ....models.settings.provider_profiles import DEEPSEEK_OFFICIAL_IDS
from ....models.tasks.entities import ProgressCallback, report_progress
from ...settings.api_keys import provider_api_key
from ...settings.defaults import configured_settings_dao
from ...settings.provider_profiles import (
    provider_endpoint,
    resolve_provider_profile,
    resolve_provider_profile_or_default,
)
from ..core.protocols import VisionJianpuProvider
from ..core.registry import create_provider
from ..core.schemas import AiTranscriptionResult, TranscribedScorePage
from .merging import first_present, merge_page_jianpu_texts
from .normalization import clean_jianpu_text, ensure_jianpu_header
from .preparation import prepare_score_pages
from .validation import validate_jianpu_text


def _configured_api_key(settings: dict[str, str], provider_id: str) -> str:
    return provider_api_key(settings, "ai", provider_id) or (
        AI_API_KEY
        if provider_id == AI_PROVIDER and provider_id != DEEPSEEK_OFFICIAL_IDS["ai"]
        else ""
    )


_TAIL_LINE_COUNT = 6


def previous_page_context(text: str) -> str:
    """下一页转写用的衔接提示：上一页末尾几行 + 续接段不重新编号。

    逐页转写时模型看不到上一页，印刷谱里跨页的房子括号（续接段左端没有
    数字）很容易被当成新的一栋重新写 ``{N.}``，合并后就成了同号重复。
    """
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith(("// @page", "// @part"))
    ]
    if not lines:
        return ""
    tail = "\n".join(lines[-_TAIL_LINE_COUNT:])
    return (
        "【上一页末尾（仅用于衔接，不要重复转写）】\n"
        f"{tail}\n"
        "若本页开头的跳房子括号是从上一页延续过来的（括号左端没有印刷数字），"
        "不要写 {N.}，直接从本页第一个音符开始写。"
    )


class AiTranscriptionService:
    def __init__(
        self,
        provider: VisionJianpuProvider | str | None = None,
    ) -> None:
        if isinstance(provider, VisionJianpuProvider):
            self.provider = provider
        elif provider:
            self.provider = _create_named_or_profile_provider(provider)
        else:
            settings = configured_settings_dao().get_all()
            profile = resolve_provider_profile_or_default(
                "ai", settings.get("ai_provider")
            )
            base_url, model = provider_endpoint(settings, "ai", profile)
            self.provider = create_provider(
                profile.provider,
                base_url=base_url,
                model=model,
                api_key=_configured_api_key(settings, profile.id),
            )

    def transcribe(
        self,
        input_path: str | Path,
        output_dir: str | Path,
        *,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        instrument_profile: InstrumentProfile = "general",
        title: str | None = None,
        render_dpi: int,
        max_pages: int | None = None,
        extra_prompt: str | None = None,
        normalize: bool = True,
        check_measure_durations: bool = False,
        progress_callback: ProgressCallback | None = None,
    ) -> AiTranscriptionResult:
        instrument_profile = normalize_instrument_profile(instrument_profile)
        source = Path(input_path).resolve()
        out_dir = Path(output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        report_progress(progress_callback, "ai_prepare", 10, msg("progress.aiPrepare"))
        prepared_pages = prepare_score_pages(
            source,
            out_dir / "pages",
            dpi=render_dpi,
            max_pages=max_pages,
        )
        if not prepared_pages:
            raise AITranscriptionError(
                f"No transcribable score pages found in {source}"
            )

        report_progress(
            progress_callback,
            "ai_prepare",
            20,
            msg("progress.aiPrepared", count=len(prepared_pages)),
        )
        pages: list[TranscribedScorePage] = []
        warnings: list[LocalizedMessage] = []
        total_pages = len(prepared_pages)
        profile_prompt = instrument_prompt(instrument_profile)
        combined_prompt = (
            f"{profile_prompt}\n{extra_prompt.strip()}"
            if extra_prompt and extra_prompt.strip()
            else profile_prompt
        )
        for index, prepared in enumerate(prepared_pages):
            start_percent = 20 + int(index / total_pages * 60)
            report_progress(
                progress_callback,
                "ai_transcribe",
                start_percent,
                msg("progress.aiPage", page=prepared.page_index + 1),
            )
            page_prompt = combined_prompt
            if index > 0:
                # 逐页转写看不到上一页，跨页的房子/连线容易被重新起头。
                # 把上一页末尾几行作为衔接参考，并明确“续接段不写 {N.}”。
                context = previous_page_context(pages[-1].jianpu_text)
                if context:
                    page_prompt = f"{combined_prompt}\n\n{context}"
            result = self.provider.transcribe_page(
                prepared.image_path,
                target_key=target_key,
                title=title,
                page_index=prepared.page_index,
                extra_prompt=page_prompt,
            )
            report_progress(
                progress_callback,
                "ai_validate",
                start_percent,
                msg("progress.aiValidate", page=prepared.page_index + 1),
            )
            page_text = ensure_jianpu_header(
                clean_jianpu_text(result.jianpu_text),
                target_key=result.key or target_key,
                meter=result.meter,
                title=result.title or title,
                tempo=result.tempo,
                instrument_profile=instrument_profile,
            )
            normalized_text, validation_errors = validate_jianpu_text(
                page_text,
                title=result.title or title,
                normalize=normalize,
                accidental_mode=accidental_mode,
                check_measure_durations=check_measure_durations,
            )
            for error in validation_errors:
                error.params["sourcePage"] = prepared.page_index + 1
                warnings.append(error)
            pages.append(
                TranscribedScorePage(
                    prepared=prepared,
                    result=result,
                    jianpu_text=normalized_text,
                    validation_errors=validation_errors,
                )
            )
            end_percent = 20 + int((index + 1) / total_pages * 60)
            report_progress(
                progress_callback,
                "ai_transcribe",
                end_percent,
                msg("progress.aiPageDone", page=prepared.page_index + 1),
            )

        report_progress(progress_callback, "ai_merge", 84, msg("progress.aiMerge"))
        merged = merge_page_jianpu_texts(
            [page.jianpu_text for page in pages],
            target_key=target_key,
            title=title or first_present([page.result.title for page in pages]),
            instrument_profile=instrument_profile,
        )
        # 页级校验无法发现跨页分谱缺失。合并后补报文档结构错误，草稿仍可编辑。
        if len(pages) > 1:
            _, document_errors = validate_jianpu_text(merged, normalize=False)
            warnings.extend(document_errors)
        return AiTranscriptionResult(
            source_path=source,
            pages=pages,
            merged_jianpu_text=merged,
            warnings=warnings,
        )


def _create_named_or_profile_provider(provider: str) -> VisionJianpuProvider:
    try:
        profile = resolve_provider_profile("ai", provider)
    except ValueError:
        return create_provider(provider)
    return create_provider(
        profile.provider,
        base_url=profile.base_url,
        model=profile.model,
        api_key=_configured_api_key(configured_settings_dao().get_all(), profile.id),
    )
