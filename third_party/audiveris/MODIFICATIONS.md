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
| Overlay export | `omr/score/ScoreTransOverlayExporter.java`, `ScoreTransHitGeometry.java`, `ScoreTransGlyphs.java`, `ScoreTransCandidates.java` (new) | Exports a transparent PNG overlay of recognised symbols and a JSON source map aligned with the MusicXML output. |
| Candidate registry | `omr/score/ScoreTransCandidateRegistry.java` (new) | Records note-head candidates and persists them per sheet so the desktop app can offer alternative readings. |
| Provenance | `omr/score/ScoreTransProvenance.java` (new) | Produces deterministic IDs and source locations for MusicXML elements. |
| MusicXML builder | `omr/score/PartwiseBuilder.java` | Writes provenance IDs for mapped clefs, keys, notes, time signatures, wedges, and pedals. Synthetic signatures and rests retain their MusicXML content without an ID. |
| Sheet model | `omr/sheet/Sheet.java`, `omr/sheet/note/NoteHeadsBuilder.java` | Stores candidate locations on the sheet and records candidates while heads are built. |
| Glyph model | `omr/glyph/Glyph.java`, `omr/glyph/Shape.java` | Exposes glyph identity/bounds needed by the overlay exporter. |
| Symbol interpreters | `omr/sig/inter/DynamicsInter.java`, `LyricItemInter.java`, `MetronomeInter.java`, `StaffBarlineInter.java` | Small robustness fixes for symbol interpretation. |
| Sheet builders | `omr/sheet/Book.java`, `beam/MultipleRestsBuilder.java`, `rhythm/MeasureStack.java`, `sheet/ui/SheetPainter.java` | Small fixes and accessors needed by the export pipeline. |
| Text handling | `omr/step/OmrStep.java`, `omr/text/`, `omr/sheet/Params.java` | Removed Java text recognition, OCR-specific scanners, the `TEXTS` step, and language settings. The score model still supports existing text symbols for MusicXML export. Score Trans extracts text with its Python pipeline. |
| Image input and output | `omr/image/ImageLoading.java`, `omr/CLI.java`, `omr/sheet/` | Raster input uses ImageIO. Removed native PDF decoding, PDF printing, and the font PDF diagnostic tool. Score Trans rasterizes uploaded PDFs before invoking the engine. |
| Options | `omr/score/ui/BookParameters.java` and resource bundles, `omr/ui/ViewParameters.java` | Removed OCR-related options that no longer apply. |
| Desktop integration | `omr/Main.java`, `omr/CLI.java` | Runs headless and requires `-batch` for score processing. Removed the native application window, menus, desktop log pane, training and sample browser windows, and plugin integration. |
| Batch resources | `app/res/`, `app/dev/icons/`, and Java resource bundles | Removed desktop logos, splash screens, icons, and retired menu resources. The bundled classifier and score fonts still support recognition and overlay rendering. |
| Batch dependencies | `app/build.gradle`, `omr/WellKnowns.java` | Removed the desktop look and feel, the JPEG 2000 ImageIO plugin, and the JNA-based Linux monitor-scaling probe. Retained standard ImageIO support, JFreeChart, and sample repository tools. |
| Book versions | `omr/sheet/Versions.java` | Removed the online release checker and its GitHub API and Markdown dependencies. Kept local compatibility checks and saved-sheet upgrades. |
| Build | `app/build.gradle`, `gradle.properties`, `settings.gradle` | Removed Tesseract, Leptonica, PDFBox, iText, Flatpak, and upstream test dependencies. Declared Commons IO directly at the previously resolved version for the classifier and logger. Made the maximum heap configurable and adjusted the build for a self-contained distribution. |

Removed upstream files include the Tesseract package, text scanners and OCR language table, PDF output classes, desktop window and action resources, trainer and sample browser UI, plugin package, and upstream unit tests. Off-screen music painting and symbol data still produce the Score Trans overlay and source map.

Existing `.omr` books may record the retired `TEXTS` step. The step-list reader
discards that token and preserves all other completed steps so a previously
processed sheet remains exportable. The writer stores the current steps only.
Keep this reader support while Score Trans can open books written before the
text-stage removal.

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
