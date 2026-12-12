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

import java.awt.Rectangle;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.audiveris.omr.classifier.Evaluation;
import org.audiveris.omr.classifier.ShapeClassifier;
import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.glyph.GlyphFactory;
import org.audiveris.omr.glyph.GlyphGroup;
import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.glyph.ShapeSet;
import org.audiveris.omr.sheet.Sheet;
import org.audiveris.omr.sig.inter.AbstractNoteInter;
import org.audiveris.omr.sig.inter.AbstractPauseInter;
import org.audiveris.omr.sig.inter.AbstractTimeInter;
import org.audiveris.omr.sig.inter.AlterInter;
import org.audiveris.omr.sig.inter.ArpeggiatoInter;
import org.audiveris.omr.sig.inter.ArticulationInter;
import org.audiveris.omr.sig.inter.AugmentationDotInter;
import org.audiveris.omr.sig.inter.BowInter;
import org.audiveris.omr.sig.inter.ClefInter;
import org.audiveris.omr.sig.inter.DynamicsInter;
import org.audiveris.omr.sig.inter.FermataInter;
import org.audiveris.omr.sig.inter.FingeringInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.KeyInter;
import org.audiveris.omr.sig.inter.OrnamentInter;
import org.audiveris.omr.sig.inter.PedalInter;
import org.audiveris.omr.sig.inter.PluckingInter;
import org.audiveris.omr.sig.inter.RestInter;
import org.audiveris.omr.sig.inter.SlurInter;
import org.audiveris.omr.sig.inter.TimeNumberInter;
import org.audiveris.omr.sig.inter.TimePairInter;
import org.audiveris.omr.sig.inter.TupletInter;
import org.audiveris.omr.sig.inter.WedgeInter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** 合并分类器与谱面对象的候选记号，按统一分值排序。 */
final class ScoreTransCandidates
{
    private static final Logger logger = LoggerFactory.getLogger(
            ScoreTransCandidates.class);

    private ScoreTransCandidates ()
    {
    }

    static String candidateJson (Inter inter, Sheet sheet)
    {
        return exportCandidateJson(candidatesFor(inter, sheet, candidateTag(inter)));
    }

    static String candidateJson (List<ScoreTransCandidateRegistry.Candidate> candidates)
    {
        final StringBuilder json = new StringBuilder("[");
        for (int i = 0; i < candidates.size(); i++) {
            if (i > 0) json.append(',');
            final ScoreTransCandidateRegistry.Candidate candidate = candidates.get(i);
            json.append("{\"shape\":\"").append(candidate.shape())
                    .append("\",\"score\":")
                    .append(String.format(java.util.Locale.ROOT, "%.6f", candidate.score()))
                    .append(",\"score_kind\":\"")
                    .append(ScoreTransCandidateRegistry.SCORE_KIND).append("\"}");
        }
        return json.append(']').toString();
    }

    private static String exportCandidateJson (List<ExportCandidate> candidates)
    {
        final StringBuilder json = new StringBuilder("[");
        for (int i = 0; i < candidates.size(); i++) {
            if (i > 0) json.append(',');
            final ExportCandidate candidate = candidates.get(i);
            json.append("{\"shape\":\"").append(candidate.shape())
                    .append("\",\"score\":")
                    .append(String.format(java.util.Locale.ROOT, "%.6f", candidate.score()))
                    .append(",\"score_kind\":\"").append(candidate.scoreKind()).append("\"}");
        }
        return json.append(']').toString();
    }

    private static List<ExportCandidate> candidatesFor (Inter inter,
                                                         Sheet sheet,
                                                         String family)
    {
        if (family == null) return List.of();
        if ("key".equals(family) && inter instanceof KeyInter key) {
            final List<ExportCandidate> composed = keyCandidates(key, sheet);
            if (!composed.isEmpty()) return composed;
        }
        if ("time-whole".equals(family) && inter instanceof TimePairInter pair) {
            return timePairCandidates(pair, sheet);
        }
        final Map<String, ExportCandidate> byShape = new LinkedHashMap<>();
        if ("head".equals(family)) {
            for (ScoreTransCandidateRegistry.Candidate candidate
                    : noteheadCandidates(sheet, inter.getBounds(), inter.getGlyph())) {
                byShape.put(candidate.shape(), new ExportCandidate(
                        candidate.shape(), candidate.score(),
                        ScoreTransCandidateRegistry.SCORE_KIND));
            }
        }

        final Glyph glyph;
        if (inter.getGlyph() != null) {
            glyph = inter.getGlyph();
        } else if ("clef".equals(family) || "key".equals(family)) {
            // Compound clefs/keys may need their component glyphs reunited.
            // Do not synthesize glyphs for large slur/tuplet bounds: that scans
            // the whole sheet and classifies unrelated notes inside the bounds.
            glyph = glyphForInterBounds(sheet, inter.getBounds());
        } else {
            glyph = null;
        }
        if (glyph != null) {
            final Evaluation[] evaluations;
            try {
                evaluations = ShapeClassifier.getInstance().getNaturalEvaluations(
                        glyph, Math.max(1, sheet.getInterline()));
            } catch (RuntimeException ex) {
                logger.debug("Could not evaluate candidates for inter {}", inter.getId(), ex);
                return sortedTopCandidates(inter, byShape);
            }
            for (Evaluation evaluation : evaluations) {
                final String shape = evaluation.shape.toString();
                if (!isSupportedCandidate(family, shape)) continue;
                byShape.merge(shape, new ExportCandidate(
                                shape, evaluation.grade, "audiveris_shape_classifier"),
                        (existing, candidate) -> candidate.score() > existing.score()
                                ? candidate : existing);
            }
        }
        return sortedTopCandidates(inter, byShape);
    }

    /** Compose key-signature candidates from the real scores of member accidentals. */
    private static List<ExportCandidate> keyCandidates (KeyInter key, Sheet sheet)
    {
        final List<Inter> members = key.getMembers();
        if (members.isEmpty()) return List.of();
        final List<Evaluation[]> memberEvaluations = new ArrayList<>();
        try {
            for (Inter member : members) {
                final Glyph glyph = member.getGlyph() != null
                        ? member.getGlyph() : glyphForInterBounds(sheet, member.getBounds());
                if (glyph == null) return List.of();
                memberEvaluations.add(ShapeClassifier.getInstance().getNaturalEvaluations(
                        glyph, Math.max(1, sheet.getInterline())));
            }
        } catch (RuntimeException ex) {
            logger.debug("Could not evaluate key-signature members {}", key.getId(), ex);
            return List.of();
        }

        final Integer fifths = key.getFifths();
        int count = key.isCancel() ? members.size() : Math.abs(fifths == null ? 0 : fifths);
        if (count == 0) count = members.size();
        final Map<String, ExportCandidate> byShape = new LinkedHashMap<>();
        addKeyCandidate(byShape, memberEvaluations, Shape.FLAT, "KEY_FLAT_" + count);
        addKeyCandidate(byShape, memberEvaluations, Shape.SHARP, "KEY_SHARP_" + count);
        addKeyCandidate(byShape, memberEvaluations, Shape.NATURAL, "KEY_CANCEL");
        return sortedTopCandidates(key, byShape);
    }

    private static void addKeyCandidate (Map<String, ExportCandidate> byShape,
                                         List<Evaluation[]> memberEvaluations,
                                         Shape accidental,
                                         String keyShape)
    {
        double product = 1.0;
        for (Evaluation[] evaluations : memberEvaluations) {
            double best = -1.0;
            for (Evaluation evaluation : evaluations) {
                if (evaluation.shape == accidental) best = Math.max(best, evaluation.grade);
            }
            if (best < 0) return;
            product *= Math.max(0.0, best);
        }
        final double score = Math.pow(product, 1.0 / memberEvaluations.size());
        byShape.put(keyShape, new ExportCandidate(
                keyShape, score, "audiveris_shape_classifier_composite"));
    }

    /** Compose real classifier scores for numerator and denominator glyphs into time signatures. */
    private static List<ExportCandidate> timePairCandidates (TimePairInter pair, Sheet sheet)
    {
        final Map<Integer, Double> numeratorScores = timeNumberScores(pair.getNum(), sheet);
        final Map<Integer, Double> denominatorScores = timeNumberScores(pair.getDen(), sheet);
        final int[][] signatures = {
                {4, 4}, {2, 2}, {2, 4}, {3, 4}, {5, 4}, {6, 4},
                {3, 8}, {6, 8}, {9, 8}, {12, 8},
        };
        final Map<String, ExportCandidate> candidates = new LinkedHashMap<>();
        for (int[] signature : signatures) {
            final Double numerator = numeratorScores.get(signature[0]);
            final Double denominator = denominatorScores.get(signature[1]);
            if (numerator == null || denominator == null) continue;
            final String shape = timeShape(signature[0], signature[1]);
            final double score = Math.sqrt(Math.max(0.0, numerator) * Math.max(0.0, denominator));
            candidates.put(shape, new ExportCandidate(
                    shape, score, "audiveris_shape_classifier_composite"));
        }
        final String currentShape = shapeForInter(pair);
        candidates.putIfAbsent(currentShape, new ExportCandidate(
                currentShape, pair.getBestGrade(), "audiveris_inter_grade"));
        return topCandidates(candidates, currentShape);
    }

    private static Map<Integer, Double> timeNumberScores (TimeNumberInter number, Sheet sheet)
    {
        if (number == null) return Map.of();
        final Glyph glyph = number.getGlyph() != null
                ? number.getGlyph() : glyphForInterBounds(sheet, number.getBounds());
        if (glyph == null) return Map.of();
        final Map<Integer, Double> scores = new LinkedHashMap<>();
        try {
            for (Evaluation evaluation : ShapeClassifier.getInstance().getNaturalEvaluations(
                    glyph, Math.max(1, sheet.getInterline()))) {
                final Integer value = timeNumberValue(evaluation.shape);
                if (value != null) scores.merge(value, evaluation.grade, Math::max);
            }
        } catch (RuntimeException ex) {
            logger.debug("Could not evaluate time-signature number {}", number.getId(), ex);
        }
        return scores;
    }

    private static Integer timeNumberValue (Shape shape)
    {
        return switch (shape) {
            case TIME_ZERO -> 0;
            case TIME_ONE -> 1;
            case TIME_TWO -> 2;
            case TIME_THREE -> 3;
            case TIME_FOUR -> 4;
            case TIME_FIVE -> 5;
            case TIME_SIX -> 6;
            case TIME_SEVEN -> 7;
            case TIME_EIGHT -> 8;
            case TIME_NINE -> 9;
            case TIME_TWELVE -> 12;
            case TIME_SIXTEEN -> 16;
            default -> null;
        };
    }

    private static String timeShape (int numerator, int denominator)
    {
        return switch (numerator + "/" + denominator) {
            case "4/4" -> "TIME_FOUR_FOUR";
            case "2/2" -> "TIME_TWO_TWO";
            case "2/4" -> "TIME_TWO_FOUR";
            case "3/4" -> "TIME_THREE_FOUR";
            case "5/4" -> "TIME_FIVE_FOUR";
            case "6/4" -> "TIME_SIX_FOUR";
            case "3/8" -> "TIME_THREE_EIGHT";
            case "6/8" -> "TIME_SIX_EIGHT";
            case "9/8" -> "TIME_NINE_EIGHT";
            case "12/8" -> "TIME_TWELVE_EIGHT";
            default -> "TIME_CUSTOM";
        };
    }

    private static List<ExportCandidate> sortedTopCandidates (Inter inter,
                                                               Map<String, ExportCandidate> byShape)
    {
        final String currentShape = shapeForInter(inter);
        byShape.putIfAbsent(currentShape, new ExportCandidate(
                currentShape, inter.getBestGrade(), "audiveris_inter_grade"));
        return topCandidates(byShape, currentShape);
    }

    /**
     * Report the strongest candidates, always keeping the recognized shape selectable.
     * <p>
     * A user who switches away from the original classification must be able to switch
     * back, so the current shape replaces the weakest entry when five stronger
     * candidates would otherwise hide it.
     */
    private static List<ExportCandidate> topCandidates (Map<String, ExportCandidate> byShape,
                                                        String currentShape)
    {
        final List<ExportCandidate> sorted = new ArrayList<>(byShape.values());
        sorted.replaceAll(ScoreTransCandidates::normalizeCandidateScore);
        sorted.sort(Comparator.comparingDouble(ExportCandidate::score).reversed());
        final List<ExportCandidate> top = new ArrayList<>(
                sorted.subList(0, Math.min(5, sorted.size())));
        final boolean hasCurrent = top.stream()
                .anyMatch(candidate -> candidate.shape().equals(currentShape));
        if (!hasCurrent) {
            sorted.stream()
                    .filter(candidate -> candidate.shape().equals(currentShape))
                    .findFirst()
                    .ifPresent(current -> {
                        if (top.size() == 5) top.remove(top.size() - 1);
                        top.add(current);
                    });
        }
        return top;
    }

    static String shapeForInter (Inter inter)
    {
        if (inter instanceof KeyInter key) {
            if (key.isCancel()) return "KEY_CANCEL";
            final Integer fifths = key.getFifths();
            if (fifths == null || fifths == 0) return "KEY_CANCEL";
            return (fifths < 0 ? "KEY_FLAT_" : "KEY_SHARP_") + Math.abs(fifths);
        }
        if (inter instanceof TimePairInter pair && pair.getTimeRational() != null) {
            return switch (pair.getTimeRational().toString()) {
                case "4/4" -> "TIME_FOUR_FOUR";
                case "2/2" -> "TIME_TWO_TWO";
                case "2/4" -> "TIME_TWO_FOUR";
                case "3/4" -> "TIME_THREE_FOUR";
                case "5/4" -> "TIME_FIVE_FOUR";
                case "6/4" -> "TIME_SIX_FOUR";
                case "3/8" -> "TIME_THREE_EIGHT";
                case "6/8" -> "TIME_SIX_EIGHT";
                case "9/8" -> "TIME_NINE_EIGHT";
                case "12/8" -> "TIME_TWELVE_EIGHT";
                default -> "TIME_CUSTOM";
            };
        }
        return String.valueOf(inter.getShape());
    }

    /** Convert Audiveris' categorical inter grades and neural scores to one ranking range. */
    private static ExportCandidate normalizeCandidateScore (ExportCandidate candidate)
    {
        double score = candidate.score();
        if ("audiveris_inter_grade".equals(candidate.scoreKind())) {
            if (score >= Evaluation.MANUAL) {
                score = 1.0;
            } else if (score >= Evaluation.ALGORITHM) {
                score = 0.99;
            }
        }
        score = Double.isFinite(score) ? Math.max(0.0, Math.min(1.0, score)) : 0.0;
        return new ExportCandidate(candidate.shape(), score, candidate.scoreKind());
    }

    static List<ScoreTransCandidateRegistry.Candidate> noteheadCandidates (Sheet sheet,
                                                                                    Rectangle bounds,
                                                                                    Glyph glyph)
    {
        final List<ScoreTransCandidateRegistry.Candidate> stored =
                ScoreTransCandidateRegistry.candidatesFor(glyph);
        final List<ScoreTransCandidateRegistry.Candidate> filtered = stored.stream()
                .filter(candidate -> isSupportedCandidate("head", candidate.shape()))
                .toList();
        if (!filtered.isEmpty()) return filtered;
        return ScoreTransCandidateRegistry.candidatesNear(
                        sheet.getScoreTransNoteCandidateLocations(),
                        bounds,
                        sheet.getInterline() * 2).stream()
                .filter(candidate -> isSupportedCandidate("head", candidate.shape()))
                .toList();
    }

    /** Build a temporary classifier glyph for compound inters that do not persist one. */
    private static Glyph glyphForInterBounds (Sheet sheet, Rectangle bounds)
    {
        if (bounds == null || bounds.isEmpty()) return null;
        final List<Glyph> parts = new ArrayList<>();
        for (Glyph glyph : sheet.getGlyphIndex().getEntities()) {
            if (!glyph.getGroups().contains(GlyphGroup.SYMBOL)
                    || glyph.getRunTable() == null) continue;
            final Rectangle glyphBounds = glyph.getBounds();
            if (glyphBounds == null || !bounds.contains(glyphBounds.getCenterX(),
                    glyphBounds.getCenterY())) continue;
            final Rectangle intersection = bounds.intersection(glyphBounds);
            final double glyphArea = (double) glyphBounds.width * glyphBounds.height;
            final double overlap = (double) intersection.width * intersection.height;
            if (glyphArea > 0 && overlap / glyphArea >= 0.7) parts.add(glyph);
        }
        if (parts.isEmpty()) return null;
        return parts.size() == 1 ? parts.get(0) : GlyphFactory.buildGlyph(parts);
    }

    static boolean isSupportedCandidate (String family, String shape)
    {
        return switch (family) {
            case "head" -> Set.of(
                    "NOTEHEAD_BLACK", "NOTEHEAD_BLACK_SMALL", "NOTEHEAD_CROSS",
                    "NOTEHEAD_DIAMOND_FILLED", "NOTEHEAD_TRIANGLE_DOWN_FILLED",
                    "NOTEHEAD_CIRCLE_X", "NOTEHEAD_VOID", "NOTEHEAD_VOID_SMALL",
                    "NOTEHEAD_CROSS_VOID", "NOTEHEAD_DIAMOND_VOID",
                    "NOTEHEAD_TRIANGLE_DOWN_VOID", "NOTEHEAD_CIRCLE_X_VOID",
                    "WHOLE_NOTE", "WHOLE_NOTE_SMALL", "WHOLE_NOTE_CROSS",
                    "WHOLE_NOTE_DIAMOND", "WHOLE_NOTE_TRIANGLE_DOWN",
                    "WHOLE_NOTE_CIRCLE_X").contains(shape);
            case "rest" -> Set.of("QUARTER_REST", "HALF_REST", "WHOLE_REST",
                    "EIGHTH_REST", "ONE_16TH_REST", "ONE_32ND_REST", "ONE_64TH_REST",
                    "ONE_128TH_REST", "BREVE_REST", "LONG_REST", "HW_REST")
                    .contains(shape);
            case "alter" -> ShapeSet.Accidentals.getShapes().contains(Shape.valueOf(shape));
            case "clef" -> ShapeSet.Clefs.contains(Shape.valueOf(shape));
            case "key" -> shape.startsWith("KEY_") || shape.equals("KEY_CANCEL");
            case "time-whole", "time-custom" -> ShapeSet.WholeTimes.contains(Shape.valueOf(shape));
            case "dynamic" -> shape.startsWith("DYNAMICS_") || shape.equals("SFZ")
                    || shape.equals("SF");
            case "wedge" -> shape.equals("CRESCENDO") || shape.equals("DIMINUENDO");
            case "pedal" -> shape.equals("PEDAL_MARK") || shape.equals("PEDAL_UP_MARK");
            case "articulation" -> Set.of("STACCATO", "STACCATISSIMO", "ACCENT",
                    "STRONG_ACCENT", "TENUTO", "MARCATO").contains(shape);
            case "ornament" -> Set.of("MORDENT", "MORDENT_INVERTED", "TURN",
                    "TURN_INVERTED", "TURN_UP", "TURN_SLASH", "TR").contains(shape);
            case "fermata" -> shape.equals("FERMATA") || shape.equals("FERMATA_BELOW");
            case "pause" -> shape.equals("BREATH_MARK") || shape.equals("CAESURA");
            case "slur" -> shape.startsWith("SLUR_") || shape.equals("SLUR");
            case "tuplet" -> shape.equals("TUPLET_THREE") || shape.equals("TUPLET_SIX");
            case "fingering" -> shape.matches("DIGIT_[0-5]");
            case "plucking" -> Set.of("PLUCK_P", "PLUCK_I", "PLUCK_M", "PLUCK_A")
                    .contains(shape);
            case "bow" -> shape.equals("BOW_UP") || shape.equals("BOW_DOWN");
            case "arpeggiato" -> shape.equals("ARPEGGIATO");
            case "augmentation-dot" -> shape.equals("AUGMENTATION_DOT");
            default -> false;
        };
    }

    private static String candidateTag (Inter inter)
    {
        if (inter instanceof TimePairInter) return "time-whole";
        if (inter instanceof SlurInter) return "slur";
        if (inter instanceof TupletInter) return "tuplet";
        if (inter instanceof FingeringInter) return "fingering";
        if (inter instanceof PluckingInter) return "plucking";
        if (inter instanceof BowInter) return "bow";
        if (inter instanceof ArpeggiatoInter) return "arpeggiato";
        if (inter instanceof AugmentationDotInter) return "augmentation-dot";
        // FermataInter is an AbstractPauseInter too, so classify it first or its
        // candidate family is incorrectly restricted to breath marks and caesurae.
        if (inter instanceof FermataInter) return "fermata";
        if (inter instanceof AbstractPauseInter) return "pause";
        if (inter instanceof WedgeInter) return "wedge";
        if (inter instanceof PedalInter) return "pedal";
        if (inter instanceof RestInter) return "rest";
        if (inter instanceof AbstractNoteInter) return "head";
        if (inter instanceof AlterInter) return "alter";
        if (inter instanceof ClefInter) return "clef";
        if (inter instanceof KeyInter) return "key";
        if (inter instanceof AbstractTimeInter) return "time-whole";
        if (inter instanceof DynamicsInter) return "dynamic";
        if (inter instanceof ArticulationInter) return "articulation";
        if (inter instanceof OrnamentInter) return "ornament";
        return null;
    }

    static boolean isClickableSemantic (Inter inter)
    {
        return inter instanceof AbstractNoteInter
                || inter instanceof AlterInter
                || inter instanceof AugmentationDotInter
                || inter instanceof SlurInter
                || inter instanceof ArticulationInter
                || inter instanceof OrnamentInter
                || inter instanceof DynamicsInter
                || inter instanceof AbstractPauseInter
                || inter instanceof FermataInter
                || inter instanceof TupletInter
                || inter instanceof FingeringInter
                || inter instanceof PluckingInter
                || inter instanceof BowInter
                || inter instanceof ArpeggiatoInter
                || inter instanceof ClefInter
                || inter instanceof KeyInter
                || inter instanceof AbstractTimeInter
                || inter instanceof WedgeInter
                || inter instanceof PedalInter;
    }

    static String xmlRole (Inter inter)
    {
        if (inter instanceof TimePairInter) return "t";
        if (inter instanceof AbstractNoteInter) return "n";
        if (inter instanceof AlterInter) return "a";
        if (inter instanceof AugmentationDotInter) return "ad";
        if (inter instanceof SlurInter) return "s";
        if (inter instanceof ArticulationInter) return "ar";
        if (inter instanceof OrnamentInter) return "or";
        if (inter instanceof DynamicsInter) return "dy";
        if (inter instanceof TupletInter) return "tu";
        if (inter instanceof FingeringInter) return "fi";
        if (inter instanceof PluckingInter) return "pl";
        if (inter instanceof BowInter) return "bo";
        if (inter instanceof ArpeggiatoInter) return "ap";
        if (inter instanceof FermataInter) return "fe";
        if (inter instanceof ClefInter) return "c";
        if (inter instanceof KeyInter) return "k";
        if (inter instanceof AbstractTimeInter) return "t";
        if (inter instanceof WedgeInter) return "wg";
        if (inter instanceof PedalInter) return "pd";
        return "pa";
    }

    private record ExportCandidate (String shape, double score, String scoreKind)
    {
    }
}
