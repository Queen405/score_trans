//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                    Score Trans addition to Audiveris - created 2026-10-28.                     //
//                                                                                                //
//------------------------------------------------------------------------------------------------//
//
//  Copyright © 2026 Queen405.
//
//  This program is free software: you can redistribute it and/or modify it under the terms of the
//  GNU Affero General Public License as published by the Free Software Foundation, either version
//  3 of the License, or (at your option) any later version.
//
//  This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
//  without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
//  See the GNU Affero General Public License for more details.
//
//  You should have received a copy of the GNU Affero General Public License along with this
//  program.  If not, see <http://www.gnu.org/licenses/>.
//------------------------------------------------------------------------------------------------//

package org.audiveris.omr.score;

import ij.process.ByteProcessor;
import java.awt.Rectangle;
import java.awt.geom.Area;
import java.awt.geom.Ellipse2D;
import java.awt.geom.Point2D;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.audiveris.omr.classifier.Evaluation;
import org.audiveris.omr.classifier.ShapeClassifier;
import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.glyph.GlyphFactory;
import org.audiveris.omr.glyph.GlyphGroup;
import org.audiveris.omr.run.RunTableFactory;
import org.audiveris.omr.sheet.Sheet;
import org.audiveris.omr.sheet.Staff;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sig.inter.AbstractNoteInter;
import org.audiveris.omr.sig.inter.AbstractTimeInter;
import org.audiveris.omr.sig.inter.AlterInter;
import org.audiveris.omr.sig.inter.ClefInter;
import org.audiveris.omr.sig.inter.DynamicsInter;
import org.audiveris.omr.sig.inter.HeadInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.KeyInter;
import org.audiveris.omr.sig.inter.RestInter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import static org.audiveris.omr.run.Orientation.VERTICAL;
import static org.audiveris.omr.score.ScoreTransCandidates.candidateJson;
import static org.audiveris.omr.score.ScoreTransCandidates.isClickableSemantic;
import static org.audiveris.omr.score.ScoreTransCandidates.isSupportedCandidate;
import static org.audiveris.omr.score.ScoreTransCandidates.noteheadCandidates;
import static org.audiveris.omr.score.ScoreTransHitGeometry.appendMeasureLocator;
import static org.audiveris.omr.score.ScoreTransHitGeometry.escape;
import static org.audiveris.omr.score.ScoreTransHitGeometry.glyphArea;
import static org.audiveris.omr.score.ScoreTransHitGeometry.svgPath;

/** 补充未匹配的符头候选。已由语义对象覆盖的像素不再产生重复命中。 */
final class ScoreTransGlyphs
{
    private static final Logger logger = LoggerFactory.getLogger(
            ScoreTransGlyphs.class);

    private ScoreTransGlyphs ()
    {
    }

    /** Page 086 separates visible noteheads (>=0.83) from nearby structure fragments (<=0.43). */
    private static final double MIN_UNMAPPED_NOTEHEAD_SCORE = 0.50;
    static void appendSuspiciousGlyphs (StringBuilder json,
                                                 Sheet sheet)
    {
        json.append("],\"glyphs\":[");
        // A glyph can be shared by several inters.  In particular, a compound
        // stem/beam glyph may be referenced by a non-note inter while still
        // containing the visible notehead that the user needs to repair.  Only
        // suppress glyphs that are already owned by a note inter.
        final Set<Integer> referencedByNote = new HashSet<>();
        for (SystemInfo system : sheet.getSystems()) {
            for (Inter inter : system.getSig().vertexSet()) {
                if (inter.getGlyph() != null && inter instanceof AbstractNoteInter) {
                    referencedByNote.add(inter.getGlyph().getId());
                }
            }
        }
        boolean first = true;
        final List<GlyphExportCandidate> suspicious = new ArrayList<>();
        final List<Rectangle> semanticBounds = new ArrayList<>();
        for (SystemInfo system : sheet.getSystems()) {
            for (Inter inter : system.getSig().vertexSet()) {
                if (!inter.isRemoved() && isClickableSemantic(inter)
                        && !(inter instanceof AbstractNoteInter)
                        && inter.getBounds() != null) {
                    semanticBounds.add(inter.getBounds());
                }
            }
        }
        final int minimumHeadDimension = Math.max(7, (int) Math.ceil(sheet.getInterline() * 0.5));
        for (Glyph glyph : sheet.getGlyphIndex().getEntities()) {
            final Rectangle bounds = glyph.getBounds();
            if (bounds == null || bounds.isEmpty()
                    || !glyph.getGroups().contains(GlyphGroup.SYMBOL)
                    || glyph.getGroups().contains(GlyphGroup.VERTICAL_SEED)) {
                continue;
            }
            if (referencedByNote.contains(glyph.getId())) {
                continue;
            }
            // Keep the existing glyph-based correction path: when an unmatched
            // SYMBOL glyph has no per-glyph metadata, attach the nearest HEADS
            // scanner candidates. This preserves previously clickable glyphs while
            // location-based candidates are being improved independently.
            // A single SYMBOL glyph often contains a stem, beam and one or more
            // noteheads.  Classifying the whole glyph makes the notehead disappear
            // from the editor (and commonly classifies an accidental as a head).
            // Split disconnected components and export the useful component as its
            // own clickable candidate whenever possible.
            final List<Glyph> parts = splitGlyph(glyph);
            boolean exportedPart = false;
            for (int partIndex = 0; partIndex < parts.size(); partIndex++) {
                final Glyph part = parts.get(partIndex);
                final Rectangle partBounds = part.getBounds();
                if (!isCandidateSized(partBounds, sheet.getInterline(), minimumHeadDimension)
                        || isBeforeStaffHeader(sheet, partBounds)
                        || isCoveredBySemantic(partBounds, semanticBounds, sheet.getInterline() / 2)) {
                    continue;
                }
                final boolean repetitive = isRepeatedAcrossRows(
                        part, sheet.getGlyphIndex().getEntities(), sheet.getInterline());
                if (repetitive && isBeforeStaffHeader(sheet, partBounds)) continue;
                if (!isNoteheadLike(partBounds)) {
                    final List<GlyphExportCandidate> windows = classifyHeadWindows(
                            part, sheet.getInterline(), semanticBounds);
                    suspicious.addAll(windows);
                    exportedPart |= !windows.isEmpty();
                    continue;
                }
                final List<ScoreTransCandidateRegistry.Candidate> candidates =
                        resolvedNoteheadCandidates(sheet, partBounds, part);
                if (hasStrongNoteheadCandidate(candidates)) {
                    suspicious.add(new GlyphExportCandidate(
                            glyph, part, parts.size() == 1 ? "" : "p" + partIndex, candidates));
                    exportedPart = true;
                } else {
                    final List<GlyphExportCandidate> windows = classifyHeadWindows(
                            part, sheet.getInterline(), semanticBounds);
                    suspicious.addAll(windows);
                    exportedPart |= !windows.isEmpty();
                }
            }
            if (!exportedPart) {
                if (!isBeforeStaffHeader(sheet, bounds)
                        && !isCoveredBySemantic(bounds, semanticBounds, sheet.getInterline() / 2)) {
                    if (isCandidateSized(bounds, sheet.getInterline(), minimumHeadDimension)
                            && isNoteheadLike(bounds)) {
                        final List<ScoreTransCandidateRegistry.Candidate> candidates =
                                resolvedNoteheadCandidates(sheet, bounds, glyph);
                        if (hasStrongNoteheadCandidate(candidates)) {
                            suspicious.add(new GlyphExportCandidate(glyph, glyph, "", candidates));
                        } else {
                            suspicious.addAll(classifyHeadWindows(
                                    glyph, sheet.getInterline(), semanticBounds));
                        }
                    } else {
                        suspicious.addAll(classifyHeadWindows(
                                glyph, sheet.getInterline(), semanticBounds));
                    }
                }
            }
        }
        for (GlyphExportCandidate exported : suspicious) {
            final Glyph glyph = exported.part();
            final Rectangle bounds = glyph.getBounds();
            final List<ScoreTransCandidateRegistry.Candidate> candidates = exported.candidates();
            if (!first) json.append(',');
            first = false;
            json.append("{\"glyph_id\":\"s").append(sheet.getStub().getNumber())
                    .append(":g").append(exported.parent().getId()).append(exported.suffix());
            json.append("\",\"bounds\":{\"x\":")
                    .append(bounds.x).append(",\"y\":").append(bounds.y)
                    .append(",\"width\":").append(bounds.width)
                    .append(",\"height\":").append(bounds.height)
                    .append("},\"hit_path\":\"").append(escape(svgPath(glyphArea(glyph))))
                    .append("\",\"suspicious\":true,\"tag\":\"unrecognized-head\"")
                    .append(",\"shape\":\"UNKNOWN\",\"grade\":0,\"shape_candidates\":")
                    .append(candidateJson(candidates));
            appendMeasureLocator(json, sheet, bounds);
            json.append('}');
        }
        appendUnmatchedLocations(json, sheet);
        json.append(']');
    }

    private record GlyphExportCandidate (
            Glyph parent,
            Glyph part,
            String suffix,
            List<ScoreTransCandidateRegistry.Candidate> candidates)
    {
    }

    private static List<GlyphExportCandidate> classifyHeadWindows (Glyph parent,
                                                                    int interline,
                                                                    List<Rectangle> semanticBounds)
    {
        if (parent.getRunTable() == null) return List.of();
        final ByteProcessor source = parent.getRunTable().getBuffer();
        final int windowWidth = Math.min(source.getWidth(), Math.max(10, interline * 2));
        final int windowHeight = Math.min(source.getHeight(), Math.max(8, interline));
        if (windowWidth < 7 || windowHeight < 7) return List.of();
        final int stepX = Math.max(3, interline / 2);
        final int stepY = Math.max(2, interline / 3);
        final List<GlyphExportCandidate> result = new ArrayList<>();
        final List<Point2D> acceptedCenters = new ArrayList<>();
        for (int y = 0; y + windowHeight <= source.getHeight(); y += stepY) {
            for (int x = 0; x + windowWidth <= source.getWidth(); x += stepX) {
                final Rectangle roi = new Rectangle(x, y, windowWidth, windowHeight);
                source.setRoi(roi);
                final ByteProcessor window = (ByteProcessor) source.crop();
                int ink = 0;
                for (int py = 0; py < windowHeight; py++) {
                    for (int px = 0; px < windowWidth; px++) {
                        if (window.get(px, py) < 128) ink++;
                    }
                }
                if (ink < Math.max(12, windowWidth * windowHeight / 12)) continue;
                final Glyph probe = new Glyph(
                        parent.getLeft() + x,
                        parent.getTop() + y,
                        new RunTableFactory(VERTICAL).createTable(window));
                final Rectangle bounds = probe.getBounds();
                if (isCoveredBySemantic(bounds, semanticBounds, interline / 2)) continue;
                final List<ScoreTransCandidateRegistry.Candidate> candidates =
                        classifyNoteheadGlyph(probe, interline).stream()
                                .filter(candidate -> Double.isFinite(candidate.score())
                                        && candidate.score() >= MIN_UNMAPPED_NOTEHEAD_SCORE)
                                .toList();
                if (candidates.isEmpty() || !isNoteheadLike(bounds)) continue;
                final Point2D center = new Point2D.Double(
                        bounds.getCenterX(), bounds.getCenterY());
                if (acceptedCenters.stream().anyMatch(previous ->
                        previous.distance(center) < interline * 0.8)) continue;
                acceptedCenters.add(center);
                result.add(new GlyphExportCandidate(
                        parent, probe, "c" + x + "-" + y, candidates));
            }
        }
        return result;
    }

    private static List<Glyph> splitGlyph (Glyph glyph)
    {
        if (glyph.getRunTable() == null) return List.of(glyph);
        try {
            final List<Glyph> parts = GlyphFactory.buildGlyphs(
                    glyph.getRunTable(), glyph.getTopLeft());
            return parts.isEmpty() ? List.of(glyph) : parts;
        } catch (RuntimeException ex) {
            logger.debug("Could not split glyph {} for candidate export", glyph.getId(), ex);
            return List.of(glyph);
        }
    }

    private static boolean isCandidateSized (Rectangle bounds,
                                              int interline,
                                              int minimumDimension)
    {
        return bounds != null && !bounds.isEmpty()
                && bounds.width >= minimumDimension && bounds.height >= minimumDimension
                && bounds.width <= interline * 4 && bounds.height <= interline * 4;
    }

    private static boolean isNoteheadLike (Rectangle bounds)
    {
        if (bounds == null || bounds.isEmpty()) return false;
        final double aspect = (double) bounds.width / bounds.height;
        return aspect >= 0.55 && aspect <= 2.5;
    }

    private static boolean hasStrongNoteheadCandidate (
            List<ScoreTransCandidateRegistry.Candidate> candidates)
    {
        return candidates.stream().anyMatch(candidate -> Double.isFinite(candidate.score())
                && candidate.score() >= MIN_UNMAPPED_NOTEHEAD_SCORE);
    }

    private static boolean isCoveredBySemantic (Rectangle candidate,
                                                List<Rectangle> semanticBounds,
                                                int margin)
    {
        if (candidate == null) return true;
        final Point2D center = new Point2D.Double(
                candidate.getCenterX(), candidate.getCenterY());
        return semanticBounds.stream().anyMatch(bounds -> {
            final Rectangle expanded = new Rectangle(bounds);
            expanded.grow(Math.max(0, margin), Math.max(0, margin));
            return expanded.contains(center);
        });
    }

    /**
     * Resolve notehead alternatives for an unmatched glyph. Recognition-time
     * template evidence is preferred, but an all-zero template list is not
     * useful to the editor, so fall back to the persisted shape classifier.
     */
    private static List<ScoreTransCandidateRegistry.Candidate> resolvedNoteheadCandidates (
            Sheet sheet,
            Rectangle bounds,
            Glyph glyph)
    {
        final List<ScoreTransCandidateRegistry.Candidate> nativeCandidates = noteheadCandidates(
                sheet, bounds, glyph).stream()
                // Keep weak but real template evidence. A missed head is often
                // precisely the case where every score is below the normal Inter
                // acceptance threshold; hiding those scores makes the glyph
                // impossible to repair from the editor.
                .filter(candidate -> Double.isFinite(candidate.score())
                        && candidate.score() > 0)
                .toList();
        if (!nativeCandidates.isEmpty()) return nativeCandidates;
        return classifyNoteheadGlyph(glyph, sheet.getInterline()).stream()
                .filter(candidate -> Double.isFinite(candidate.score())
                        && candidate.score() > 0)
                .toList();
    }

    private static boolean isBeforeStaffHeader (Sheet sheet, Rectangle bounds)
    {
        final Point2D center = new Point2D.Double(bounds.getCenterX(), bounds.getCenterY());
        for (SystemInfo system : sheet.getSystems()) {
            if (system.getBounds() == null || !system.getBounds().contains(center)) continue;
            final Staff staff = system.getClosestStaff(center);
            return staff != null && center.getX() < staff.getHeaderStop();
        }
        return false;
    }

    private static List<ScoreTransCandidateRegistry.Candidate> classifyNoteheadGlyph (Glyph glyph,
                                                                                       int interline)
    {
        try {
            return java.util.Arrays.stream(ShapeClassifier.getInstance()
                            .getNaturalEvaluations(glyph, Math.max(1, interline)))
                    .filter(evaluation -> isSupportedCandidate("head", evaluation.shape.toString()))
                    .sorted(Comparator.comparingDouble((Evaluation evaluation) -> evaluation.grade)
                            .reversed())
                    .limit(5)
                    .map(evaluation -> new ScoreTransCandidateRegistry.Candidate(
                            evaluation.shape.toString(), evaluation.grade))
                    .toList();
        } catch (RuntimeException ex) {
            logger.debug("Could not classify unmatched notehead glyph {}", glyph.getId(), ex);
            return List.of();
        }
    }

    /** Export weak native notehead matches directly; many missed heads have no standalone glyph. */
    private static void appendUnmatchedLocations (StringBuilder json,
                                                  Sheet sheet)
    {
        final List<Rectangle> existing = new ArrayList<>();
        final List<Rectangle> nonHeadSymbolBounds = new ArrayList<>();
        for (SystemInfo system : sheet.getSystems()) {
            for (Inter inter : system.getSig().vertexSet()) {
                if (inter instanceof HeadInter && inter.getBounds() != null) {
                    final Rectangle bounds = inter.getBounds();
                    // Suppress only detections that overlap an existing head. A full
                    // interline margin hides legitimate nearby chord tones.
                    bounds.grow(Math.max(2, sheet.getInterline() / 5),
                            Math.max(2, sheet.getInterline() / 5));
                    existing.add(bounds);
                } else if ((inter instanceof AlterInter
                        || inter instanceof ClefInter
                        || inter instanceof KeyInter
                        || inter instanceof AbstractTimeInter
                        || inter instanceof DynamicsInter
                        || inter instanceof RestInter)
                        && inter.getBounds() != null) {
                    nonHeadSymbolBounds.add(inter.getBounds());
                }
            }
        }
        final List<ScoreTransCandidateRegistry.LocationCandidate> locations =
                new ArrayList<>(ScoreTransCandidateRegistry.locations(
                        sheet.getScoreTransNoteCandidateLocations()));
        locations.sort(Comparator.comparingDouble(
                (ScoreTransCandidateRegistry.LocationCandidate location) ->
                        location.candidates().stream()
                                .filter(candidate -> isSupportedCandidate("head", candidate.shape()))
                                .mapToDouble(ScoreTransCandidateRegistry.Candidate::score)
                                .max().orElse(0)).reversed());
        final List<Point2D> acceptedLocations = new ArrayList<>();
        for (ScoreTransCandidateRegistry.LocationCandidate location : locations) {
            final List<ScoreTransCandidateRegistry.Candidate> candidates = location.candidates()
                    .stream().filter(candidate -> isSupportedCandidate("head", candidate.shape()))
                    .filter(candidate -> Double.isFinite(candidate.score())
                            && candidate.score() >= MIN_UNMAPPED_NOTEHEAD_SCORE)
                    .toList();
            if (candidates.isEmpty()) continue;
            final Point2D point = new Point2D.Double(location.x(), location.y());
            final int interline = Math.max(1, sheet.getInterline());
            final Rectangle pointBounds = new Rectangle(
                    (int) Math.rint(point.getX()),
                    (int) Math.rint(point.getY()),
                    1,
                    1);
            if (isCoveredBySemantic(pointBounds, nonHeadSymbolBounds,
                    interline / 2)) continue;
            if (acceptedLocations.stream().anyMatch(previous ->
                    Math.abs(previous.getX() - point.getX()) <= interline * 1.5
                            && Math.abs(previous.getY() - point.getY()) <= interline * 0.60)) continue;
            SystemInfo system = null;
            Staff staff = null;
            double nearestStaffDistance = Double.MAX_VALUE;
            for (SystemInfo candidate : sheet.getSystems()) {
                final Staff candidateStaff = candidate.getClosestStaff(point);
                if (candidateStaff == null) continue;
                final double staffDistance = Math.abs(
                        point.getY() - candidateStaff.getFirstLine().yAt(point.getX()));
                if (staffDistance < nearestStaffDistance) {
                    nearestStaffDistance = staffDistance;
                    system = candidate;
                    staff = candidateStaff;
                }
            }
            if (system == null || staff == null
                    || nearestStaffDistance > Math.max(8, interline * 8)) continue;
            if (staff.isTablature()) continue;
            if (point.getX() < staff.getHeaderStop()) continue;
            final int staffInterline = Math.max(1, staff.getSpecificInterline());
            final double pitch = staff.pitchPositionOf(point);
            if (Math.abs(pitch) > staff.getLineCount() + 12) continue;
            final Rectangle bounds = new Rectangle(location.x() - staffInterline / 2,
                    location.y() - staffInterline / 3, Math.max(5, staffInterline),
                    Math.max(5, 2 * staffInterline / 3));
            if (existing.stream().anyMatch(area -> area.intersects(bounds))) continue;
            if (json.charAt(json.length() - 1) != '[') json.append(',');
            final String id = "s" + sheet.getStub().getNumber() + ":p"
                    + location.x() + "-" + location.y();
            json.append("{\"glyph_id\":\"").append(id)
                    .append("\",\"bounds\":{\"x\":").append(bounds.x)
                    .append(",\"y\":").append(bounds.y)
                    .append(",\"width\":").append(bounds.width)
                    .append(",\"height\":").append(bounds.height)
                    .append("},\"hit_path\":\"").append(escape(svgPath(
                            new Area(new Ellipse2D.Double(bounds.x, bounds.y,
                                    bounds.width, bounds.height)))))
                    .append("\",\"suspicious\":true,\"tag\":\"unrecognized-head\"")
                    .append(",\"shape\":\"UNKNOWN\",\"grade\":0,\"staff\":\"")
                    .append(staff.getId()).append("\",\"pitch\":")
                    .append(String.format(java.util.Locale.ROOT, "%.3f", pitch))
                    .append(",\"shape_candidates\":").append(candidateJson(candidates));
            appendMeasureLocator(json, sheet, bounds);
            json.append('}');
            existing.add(bounds);
            acceptedLocations.add(point);
        }
    }

    private static boolean isRepeatedAcrossRows (Glyph target,
                                                 List<Glyph> glyphs,
                                                 int interline)
    {
        final Rectangle box = target.getBounds();
        if (box == null) return false;
        final List<Integer> rowPositions = new ArrayList<>();
        final int xTolerance = Math.max(2, interline / 3);
        for (Glyph other : glyphs) {
            if (other.getId() == target.getId()) continue;
            final Rectangle otherBox = other.getBounds();
            if (otherBox == null || otherBox.isEmpty()) continue;
            if (Math.abs(otherBox.getCenterX() - box.getCenterX()) <= xTolerance
                    && Math.abs(otherBox.width - box.width) <= Math.max(2, interline / 3)
                    && Math.abs(otherBox.height - box.height) <= Math.max(2, interline / 3)) {
                rowPositions.add(otherBox.y + (otherBox.height / 2));
            }
        }
        rowPositions.add(box.y + (box.height / 2));
        rowPositions.sort(Integer::compareTo);

        final List<Integer> largeGaps = new ArrayList<>();
        for (int i = 1; i < rowPositions.size(); i++) {
            final int gap = rowPositions.get(i) - rowPositions.get(i - 1);
            if (gap >= interline * 4) largeGaps.add(gap);
        }
        for (int i = 1; i < largeGaps.size(); i++) {
            final int previous = largeGaps.get(i - 1);
            final int current = largeGaps.get(i);
            if (Math.abs(previous - current) <= Math.max(interline * 2, previous / 5)) {
                return true;
            }
        }
        return false;
    }
}
