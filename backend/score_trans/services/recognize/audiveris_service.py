from pathlib import Path

from ...models.settings.config import ToolConfig
from ...models.tasks.entities import OmrObserver
from ...services.files.musicxml import read_musicxml_text
from .external_tools import recognize_with_audiveris


def read_audiveris_musicxml(path: str | Path) -> str:
    """Read either plain MusicXML or Audiveris' compressed MXL output."""
    return read_musicxml_text(Path(path))


class AudiverisService:
    def recognize(
        self,
        input_file: str | Path,
        output_dir: str | Path,
        config: ToolConfig,
        *,
        observer: OmrObserver | None = None,
    ) -> Path:
        options = {"observer": observer} if observer is not None else {}
        return recognize_with_audiveris(
            Path(input_file), Path(output_dir), config, **options
        )
