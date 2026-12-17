import type { SettingsUpdateRequest } from '../models/types'
import type { SettingsDraft } from './settingsDraft'

/** 在异步保存目录之前，固定本次草稿对应的识别工具设置。 */
export function recognitionToolSettings(
  next: SettingsDraft, baseline: SettingsDraft | null,
): SettingsUpdateRequest {
  return {
    // 只在用户修改路径时提交，避免用旧草稿覆盖已切换的识别引擎。
    audiveris_path: next.audiverisPath === baseline?.audiverisPath
      ? undefined
      : next.audiverisPath,
    java_home: next.javaHome,
    audiveris_max_heap: next.audiverisMaxHeap as '1g' | '2g' | '3g' | '4g',
    ai_review_enabled: next.aiReviewEnabled,
    ai_review_thinking: next.aiReviewThinking,
    ai_review_effort: next.aiReviewEffort,
    ai_review_concurrency: next.aiReviewConcurrency,
    omr_max_parallel_pages: next.omrMaxParallelPages,
    audiveris_max_pixel_count: next.audiverisMaxPixelCount,
    audiveris_scan_extra_candidates: next.audiverisScanExtraCandidates,
    audiveris_step_timeout_seconds: next.audiverisStepTimeoutSeconds,
    audiveris_binarization_threshold: next.audiverisBinarizationThreshold,
    pdf_upload_dpi: next.pdfUploadDpi,
    copista_confidence: next.copistaConfidence,
    copista_candidate_floor: next.copistaCandidateFloor,
    copista_candidates: next.copistaCandidates,
    copista_attention: next.copistaAttention,
    audiveris_auto_upscale: next.audiverisAutoUpscale,
    audiveris_min_image_edge: next.audiverisMinImageEdge,
  }
}
