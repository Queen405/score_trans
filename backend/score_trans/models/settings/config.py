from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

MIN_OMR_PARALLEL_PAGES = 1
MAX_OMR_PARALLEL_PAGES = 4
DEFAULT_OMR_MAX_PARALLEL_PAGES = 2


@dataclass(slots=True)
class ToolConfig:
    omr_engine: str = ""
    audiveris_path: str = ""
    java_home: str = ""
    work_dir: Path = Path("work")
    audiveris_step: str = ""
    audiveris_force: bool = False
    audiveris_save: bool = True
    audiveris_swap: bool = False
    audiveris_transcribe: bool = False
    audiveris_sheets: str = ""
    audiveris_constants: str = ""
    audiveris_extra_args: str = ""
    audiveris_max_heap: str = "3g"
    audiveris_max_pixel_count: str = "20000000"
    audiveris_scan_extra_candidates: bool = True
    audiveris_step_timeout_seconds: int = 120
    audiveris_binarization_threshold: int = 0
    pdf_upload_dpi: int = 0
    copista_confidence: int = 5
    copista_candidate_floor: float = 1.0
    copista_candidates: bool = False
    copista_attention: bool = False
    audiveris_auto_upscale: bool = True
    audiveris_min_image_edge: int = 2500
    enable_omr_ocr: bool = False
    jianpu_measure_duration_check: bool = True
