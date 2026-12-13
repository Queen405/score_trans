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
| Overlay colors | `omr/ui/Colors.java`, `omr/glyph/Shape.java` | Gives single, double and triple tremolos an orange default color in the graded overlay. Preserves grade opacity and diagnostic colors. |
| Multiple-rest color | `omr/ui/Colors.java`, `omr/glyph/Shape.java`, `omr/sheet/ui/SheetGradedPainter.java` | Paints a multiple rest and its linked count in cyan with the same opacity. Leaves time signatures and repeat counts unchanged. |
| Candidate registry | `omr/score/ScoreTransCandidateRegistry.java` (new), `omr/sheet/note/HeadsStep.java` | Clusters note-head candidates using a separate spatial index per system. Combines parallel results in system order. Preserves scan order and nearest-candidate tie breaking when writing the sheet. |
| Provenance | `omr/score/ScoreTransProvenance.java` (new) | Produces deterministic IDs and source locations for MusicXML elements. |
| MusicXML builder | `omr/score/PartwiseBuilder.java` | Writes provenance IDs for mapped clefs, keys, notes, time signatures, wedges, and pedals. Synthetic signatures and rests retain their MusicXML content without an ID. Skips wedge events attached to chords without a time offset or reference note so the measure can still be exported. |
| MusicXML tuplet boundaries | `omr/score/PartwiseBuilder.java` | Writes both the start and stop of a single-chord tuplet on its first note, releasing the number before the next group. |
| Ledger recognition | `omr/sheet/ledger/LedgersBuilder.java`, `LedgersFilter.java`, `LedgersPostAnalysis.java` | Uses the interline to limit ledger thickness on one-pixel staff lines. Keeps ledger candidates spanning weak beam hooks and includes the nominal interline in the spacing check. |
| Note recognition | `omr/sheet/note/NoteHeadsBuilder.java`, `omr/sig/inter/HeadInter.java`, `omr/sheet/ProcessingSwitches.java` | Tries both vertical directions on lines and a second whole-note template at nominal staff size for weak matches. Uses the selected template for glyph retrieval. Checks weak heads for sharp strokes and time digits. Enables cross heads by default and checks the contrast of diagonal strokes on pitched staves. |
| MusicXML divisions | `omr/score/Page.java` | Includes a quarter note when computing the time unit, even on pages with only long durations. |
| Expanded rest locations | `omr/score/ScoreTransHitGeometry.java`, `omr/score/PartwiseBuilder.java` | Counts all exported measures in a multiple rest before locating correction candidates in a later measure of the same movement. |
| Multiple-rest boundaries | `omr/score/PartwiseBuilder.java` | Writes the right barline and any closing repeat on the last measure of the expanded rest. |
| Barline conflicts | `omr/sheet/rhythm/MeasuresBuilder.java`, `omr/sheet/time/BasicTimeBuilder.java` | Checks isolated thick bars just after a boundary for aligned time digits before allocating measures. |
| Staff barlines | `omr/sig/SigReducer.java` | Rechecks staff barline membership before each removal so that simultaneous exclusions cannot remove the last stroke. |
| Clipped time digits | `omr/sheet/time/TimeBuilder.java`, `HeaderTimeBuilder.java`, `BasicTimeBuilder.java` | Checks a missing header numerator below the top line when a denominator is present. Allows aligned matching digits to support each other after a barline and checks for clipping at the right edge. |
| Percussion export | `omr/score/PartwiseBuilder.java` | Scopes percussion instruments to their logical part. Preserves unpitched notes, durations and beams when a later system has a percussion clef without a drum set in the part header. |
| Beam scale | `omr/sheet/ScaleBuilder.java` | Checks a suspected larger interline against repeated staff spacing. Uses long horizontal strips to distinguish beam thickness from frequent short text strokes on single-scale sheets. |
| Beam extension | `omr/sheet/beam/BeamsBuilder.java` | Checks for a gap before extending a beam to a nearby spot, keeping detached accidentals out of the beam. |
| Multiple-rest strokes | `omr/sheet/beam/BeamsBuilder.java`, `BeamsStep.java`, `MultipleRestsBuilder.java`, `omr/sig/relation/MultipleRestSerifRelation.java` | Checks thick bars for two serifs on the staff middle line and uses serif support during reduction. |
| Multiple-rest counts | `omr/sheet/symbol/MeasureCountsBuilder.java` (new), `SymbolsLinker.java`, `omr/ui/symbol/MusicFont.java` | Reads the complete count from aligned digits above a rest. Rejects overlapping digit candidates and preserves an interior zero when painting a three-digit count. |
| Isolated tremolo strokes | `omr/sheet/symbol/TremolosBuilder.java` | Uses diagonal contrast to distinguish single strokes from horizontal rests. Checks displaced whole heads in separate columns. |
| Thin stems | `omr/sheet/stem/StemChecker.java`, `VerticalsBuilder.java`, `StemsRetriever.java` | Allows a one-pixel stem to straddle two columns during seed collection, checking and linking. Preserves the measured thickness for beam detection and head template placement. |
| Beamed grace notes | `omr/sig/inter/BeamGroupInter.java`, `omr/sheet/note/NoteHeadsBuilder.java`, `omr/sheet/stem/BeamLinker.java`, `HeadLinker.java`, `StemsRetriever.java`, `omr/sig/SigReducer.java` | Checks repeated pairs of closely spaced beams on single-scale sheets for small black heads at stem seeds. Uses the same beam size criterion for stem linking and exclusion. |
| Grace durations | `omr/sig/inter/AbstractFlagInter.java`, `SmallChordInter.java`, `omr/sig/relation/ChordGraceRelation.java` | Allows compact compound flags on grace stems. Links a reliable melodic grace head to a following standard chord on the same staff across a wider pitch interval. Skips empty chords when looking for a grace link. |
| Tremolos and rests | `omr/sheet/ProcessingSwitches.java`, `omr/sig/inter/RestInter.java` | Enables tremolo recognition by default. Distinguishes detached strokes near whole chords and fragments alongside stems from rectangular rests. |
| Tremolo groups | `omr/sheet/symbol/TremolosBuilder.java` (new), `LinksStep.java`, `DotFactory.java`, `omr/sig/inter/TremoloInter.java` | Measures stroke groups on the staff-free image before aggregation. Validates the attachment to a stem or whole head before replacing partial symbols. Rejects repeat dots cut from a stemmed chord. |
| Stacked time signatures | `omr/score/ScoreTransCandidates.java` | Uses the same signature list for 4/8 recognition, candidate ranking and overlay labels without changing the glyph classifier. |
| Tremolo attachment | `omr/sig/inter/TremoloInter.java` | Measures the gap to the actual vertical span of the stroke for both stems and whole heads. Rejects candidates below the relation grade threshold before replacing fragments. |
| Connection grades | `omr/sig/relation/AbstractConnection.java` | Treats exact contact as full support for a zero gap tolerance, avoiding undefined grades on tremolo stems. |
| Chords near tremolos | `omr/sheet/ledger/LedgersFilter.java`, `omr/sheet/note/NoteHeadsBuilder.java`, `omr/sheet/time/HeaderTimeBuilder.java` | Retains long thin ledgers clipped by a hook. Checks for staggered sharp strokes at weak head locations and rejects numeric time glyphs containing repeated tremolo strokes. |
| Staff headers | `omr/sheet/time/HeaderTimeBuilder.java` | Rejects weak numeric time signatures crossed by a continuous stem, leaving the chord available for head recognition. |
| Key signatures | `omr/sheet/key/KeyBuilder.java`, `omr/sig/inter/KeyInter.java` | Limits the key search to the image width and rejects changes for clefs without a pitch sequence. Keeps an isolated trailing accidental available for note recognition when the first key item is missing. |
| Mid-system time changes | `omr/sheet/time/BasicTimeBuilder.java`, `TimeBuilder.java`, `omr/sheet/symbol/InterFactory.java`, `omr/sig/inter/AbstractTimeInter.java`, `TimeWholeInter.java` | Evaluates touching digits separately after barlines, accepts 4/8 and distinguishes stacked digits from short tremolo strokes. Resolves competing readings of a digit and delegates conflict removal to the time column so both members of a validated pair survive. |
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

Run the recognition regression tests with `./gradlew :app:test` or
`gradlew.bat :app:test` on Windows.

## No warranty

This modified version is distributed in the hope that it will be useful, but
**without any warranty**, including the implied warranties of merchantability or
fitness for a particular purpose. See the GNU Affero General Public License for
details.
