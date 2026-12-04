# Modifications to Audiveris

This directory contains a **modified version of Audiveris 5.10.2**, maintained by
the Score Trans project for use as its optical music recognition (OMR) engine.

- Upstream project: <https://github.com/Audiveris/audiveris>
- Upstream version: `5.10.2`
- Upstream license: **GNU Affero General Public License v3.0 or later**
  (see [`LICENSE`](LICENSE))
- Modified source: <https://github.com/Queen405/score_trans/tree/main/third_party/audiveris>
- Release tags that contain this source:
  <https://github.com/Queen405/score_trans/tags>

The modifications are licensed under the same terms as upstream,
**AGPL-3.0-or-later**. They are not relicensed under MIT.

## How the modified Audiveris is used

Score Trans invokes the Audiveris command line as a **separate operating-system
process** (`subprocess.run` in `backend/score_trans/services/recognize/external_tools.py`).
There is no JNI, JPype, or in-process embedding. The unmodified Audiveris CLI is
extended with one extra batch option, and the resulting distribution
(`app/build/install/app`) is bundled in the installer under `third_party/audiveris/`
together with its `LICENSE` and this file.

## Summary of changes

All changes serve Score Trans's OMR pipeline: passing options from the desktop
app, exporting a transparent overlay plus a semantic source map, and giving
MusicXML elements stable IDs so the app can map recognised symbols back to
positions in the source image.

| Area | Files | Change |
| --- | --- | --- |
| Batch CLI | `omr/CLI.java`, `omr/Main.java` | Added the `-score-trans-overlay` batch option and wiring; removed Tesseract/Leptonica startup checks. |
| Overlay export | `omr/score/ScoreTransOverlayExporter.java` (new) | Exports a transparent PNG overlay of recognised symbols and a JSON source map aligned with the MusicXML output. |
| Candidate registry | `omr/score/ScoreTransCandidateRegistry.java` (new) | Records note-head candidates and persists them per sheet so the desktop app can offer alternative readings. |
| Provenance | `omr/score/ScoreTransProvenance.java` (new) | Produces deterministic IDs and source locations for MusicXML elements. |
| MusicXML builder | `omr/score/PartwiseBuilder.java` | Writes the provenance IDs for clefs, keys, notes, time signatures, wedges, and pedals. |
| Sheet model | `omr/sheet/Sheet.java`, `omr/sheet/note/NoteHeadsBuilder.java` | Stores candidate locations on the sheet and records candidates while heads are built. |
| Glyph model | `omr/glyph/Glyph.java`, `omr/glyph/Shape.java` | Exposes glyph identity/bounds needed by the overlay exporter. |
| Symbol interpreters | `omr/sig/inter/DynamicsInter.java`, `LyricItemInter.java`, `MetronomeInter.java`, `StaffBarlineInter.java` | Small robustness fixes for symbol interpretation. |
| Sheet builders | `omr/sheet/Book.java`, `beam/MultipleRestsBuilder.java`, `curve/RehearsalsBuilder.java`, `rhythm/MeasureStack.java`, `sheet/ui/SheetPainter.java` | Small fixes and accessors needed by the export pipeline. |
| Text handling | `omr/text/BlockScanner.java`, `Language.java`, `OcrUtil.java`, `SheetScanner.java`, `TextBuilder.java`, `TextLine.java`, `TextsStep.java`, `package-info.java` | Removed the bundled Tesseract OCR integration; text is left to Score Trans's own OCR pipeline. |
| Options | `omr/score/ui/BookParameters.java` and resource bundles, `omr/ui/ViewParameters.java` | Removed OCR-related options that no longer apply. |
| UI | `omr/ui/AboutAction.java`, `GuiActions.java`, `MainGui.java` and resource bundles | Removed Tesseract status and language-install actions from the Audiveris GUI. |
| Build | `app/build.gradle`, `gradle.properties`, `settings.gradle` | Removed Tesseract/Leptonica, Flatpak, and test dependencies; made the maximum heap configurable; adjusted the build for a self-contained distribution. |

Removed upstream files (not part of the shipped distribution): the
`omr/text/tesseract/` package, its resource bundles, the `AboutAction`/`GuiActions`
OCR entries, and the upstream unit tests.

## Per-file modification notices

Each modified source file carries a comment near its package declaration with the
date of the modification, for example:

```java
/*
 * Modified by Score Trans on 2026-10-24.
 * See third_party/audiveris/MODIFICATIONS.md for details.
 * This file remains part of Audiveris and is licensed under AGPL-3.0-or-later.
 */
```

New files carry the full AGPL header instead.

## Building

The build uses the Gradle wrapper in this directory and requires JDK 25:

```bash
cd third_party/audiveris
JAVA_HOME=/path/to/jdk-25 ./gradlew :app:installDist --no-daemon
# Windows: set JAVA_HOME=C:\path\to\jdk-25 && gradlew.bat :app:installDist --no-daemon
```

The resulting distribution is `app/build/install/app`. `build-app.py` copies it to
`build-resources/third_party/audiveris` and adds `LICENSE` and this file.

## No warranty

This modified version is distributed in the hope that it will be useful, but
**without any warranty**, including the implied warranties of merchantability or
fitness for a particular purpose. See the GNU Affero General Public License for
details.
