//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                   Score Trans addition to Audiveris - updated 2026-12-12.                      //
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

import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.sheet.Sheet;

import java.awt.Point;
import java.awt.Rectangle;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.WeakHashMap;

/** Recognition-time notehead template scores for the Score Trans sidecar. */
public final class ScoreTransCandidateRegistry
{
    public static final String SCORE_KIND = "audiveris_notehead_template";

    private static final Map<Sheet, LocationIndex> LOCATIONS = new WeakHashMap<>();

    private ScoreTransCandidateRegistry ()
    {
    }

    public static synchronized void beginSheet (Sheet sheet)
    {
        LOCATIONS.remove(sheet);
        sheet.setScoreTransNoteCandidateLocations(List.of());
        for (Glyph glyph : sheet.getGlyphIndex().getEntities()) {
            glyph.setScoreTransNoteCandidates(null);
        }
    }

    /** Record native template scores at a scanned location. */
    public static synchronized void record (Sheet sheet,
                                            int x,
                                            int y,
                                            Map<Shape, Double> scores)
    {
        if (!scores.isEmpty()) {
            final LocationIndex index = LOCATIONS.computeIfAbsent(
                    sheet,
                    s -> new LocationIndex(Math.max(2, s.getInterline() / 2)));
            index.record(x, y, scores);
        }
    }

    public static void recordForGlyph (Glyph glyph, Map<Shape, Double> scores)
    {
        if (glyph != null && !scores.isEmpty()) mergeOnGlyph(glyph, scores);
    }

    /** Persist the nearest match data on a recognized note's glyph before OMR save/reload. */
    public static synchronized void persistNear (Sheet sheet,
                                                 Rectangle bounds,
                                                 Glyph glyph,
                                                 int radius)
    {
        if (glyph == null) return;
        final List<Candidate> candidates = candidatesNear(sheet, bounds, radius);
        if (candidates.isEmpty()) return;
        final Map<Shape, Double> scores = new EnumMap<>(Shape.class);
        for (Candidate candidate : candidates) {
            try {
                scores.put(Shape.valueOf(candidate.shape()), candidate.score());
            } catch (IllegalArgumentException ignored) {
                // Ignore shapes unknown to this Audiveris build.
            }
        }
        mergeOnGlyph(glyph, scores);
    }

    public static synchronized List<Candidate> candidatesNear (Sheet sheet,
                                                               Rectangle bounds,
                                                               int radius)
    {
        final LocationIndex index = LOCATIONS.get(sheet);
        return (index == null) ? List.of() : findCandidatesNear(index.locations, bounds, radius);
    }

    public static List<Candidate> candidatesNear (List<String> encodedLocations,
                                                  Rectangle bounds,
                                                  int radius)
    {
        if (encodedLocations == null || encodedLocations.isEmpty() || bounds == null) {
            return List.of();
        }
        final List<LocationScores> locations = new ArrayList<>();
        for (String encoded : encodedLocations) {
            final LocationScores location = decodeLocation(encoded);
            if (location != null) locations.add(location);
        }
        return findCandidatesNear(locations, bounds, radius);
    }

    /** Native template matches recorded at locations that did not become recognized inters. */
    public static List<LocationCandidate> locations (List<String> encodedLocations)
    {
        if (encodedLocations == null || encodedLocations.isEmpty()) return List.of();
        final List<LocationCandidate> result = new ArrayList<>();
        for (String encoded : encodedLocations) {
            final LocationScores location = decodeLocation(encoded);
            if (location == null || location.scores().isEmpty()) continue;
            final List<Candidate> candidates = location.scores().entrySet().stream()
                    .sorted(Map.Entry.<Shape, Double>comparingByValue(Comparator.reverseOrder()))
                    .limit(5)
                    .map(entry -> new Candidate(entry.getKey().toString(), entry.getValue()))
                    .toList();
            result.add(new LocationCandidate(location.x(), location.y(), candidates));
        }
        return result;
    }

    public static synchronized void flush (Sheet sheet)
    {
        final LocationIndex index = LOCATIONS.remove(sheet);
        if (index != null) {
            final List<String> encoded = new ArrayList<>(
                    sheet.getScoreTransNoteCandidateLocations());
            encoded.addAll(index.locations.stream()
                    .map(ScoreTransCandidateRegistry::encodeLocation)
                    .toList());
            sheet.setScoreTransNoteCandidateLocations(encoded);
        }
    }

    private static List<Candidate> findCandidatesNear (List<LocationScores> locations,
                                                       Rectangle bounds,
                                                       int radius)
    {
        if (locations == null || locations.isEmpty() || bounds == null) return List.of();

        final double cx = bounds.getCenterX();
        final double cy = bounds.getCenterY();
        LocationScores nearest = null;
        double nearestDistance = Double.MAX_VALUE;
        for (LocationScores location : locations) {
            final double distance = squared(cx, cy, location.x(), location.y());
            if (distance < nearestDistance) {
                nearest = location;
                nearestDistance = distance;
            }
        }
        if (nearest == null || nearestDistance > (double) radius * radius) return List.of();

        final Map<Shape, Double> bestByShape = new EnumMap<>(Shape.class);
        final int mergeRadius = Math.max(1, radius / 3);
        for (LocationScores location : locations) {
            if (squared(nearest.x(), nearest.y(), location.x(), location.y())
                    <= (double) mergeRadius * mergeRadius) {
                location.scores().forEach((shape, score) ->
                        bestByShape.merge(shape, score, Math::max));
            }
        }

        return bestByShape.entrySet().stream()
                .sorted(Map.Entry.<Shape, Double>comparingByValue(Comparator.reverseOrder()))
                .limit(5)
                .map(entry -> new Candidate(entry.getKey().toString(), entry.getValue()))
                .toList();
    }

    private static String encodeLocation (LocationScores location)
    {
        return location.x() + "," + location.y() + "|" + encode(location.scores());
    }

    private static LocationScores decodeLocation (String encoded)
    {
        if (encoded == null) return null;
        final int separator = encoded.indexOf('|');
        final int comma = encoded.indexOf(',');
        if (comma <= 0 || separator <= comma) return null;
        try {
            final int x = Integer.parseInt(encoded.substring(0, comma));
            final int y = Integer.parseInt(encoded.substring(comma + 1, separator));
            return new LocationScores(x, y, decode(encoded.substring(separator + 1)));
        } catch (NumberFormatException ignored) {
            return null;
        }
    }

    public static List<Candidate> candidatesFor (Glyph glyph)
    {
        if (glyph == null) return List.of();
        final Map<Shape, Double> scores = decode(glyph.getScoreTransNoteCandidates());
        return scores.entrySet().stream()
                .sorted(Map.Entry.<Shape, Double>comparingByValue(Comparator.reverseOrder()))
                .limit(5)
                .map(entry -> new Candidate(entry.getKey().toString(), entry.getValue()))
                .toList();
    }

    private static synchronized void mergeOnGlyph (Glyph glyph, Map<Shape, Double> additions)
    {
        final Map<Shape, Double> scores = decode(glyph.getScoreTransNoteCandidates());
        additions.forEach((shape, score) -> scores.merge(shape, normalize(score), Math::max));
        glyph.setScoreTransNoteCandidates(encode(scores));
    }

    private static double normalize (double score)
    {
        if (!Double.isFinite(score)) return 0;
        return Math.max(0, Math.min(1, score));
    }

    private static Map<Shape, Double> decode (String encoded)
    {
        final Map<Shape, Double> scores = new EnumMap<>(Shape.class);
        if (encoded == null || encoded.isBlank()) return scores;
        for (String item : encoded.split(";")) {
            final int separator = item.lastIndexOf(':');
            if (separator <= 0) continue;
            try {
                final Shape shape = Shape.valueOf(item.substring(0, separator));
                final double score = Double.parseDouble(item.substring(separator + 1));
                if (Double.isFinite(score)) scores.merge(shape, score, Math::max);
            } catch (IllegalArgumentException ignored) {
                // Ignore unknown or malformed metadata from a future Audiveris version.
            }
        }
        return scores;
    }

    private static String encode (Map<Shape, Double> scores)
    {
        final StringBuilder value = new StringBuilder();
        scores.entrySet().stream()
                .sorted(Map.Entry.<Shape, Double>comparingByValue(Comparator.reverseOrder()))
                .limit(5)
                .forEach(entry -> {
                    if (!value.isEmpty()) value.append(';');
                    value.append(entry.getKey()).append(':')
                            .append(String.format(java.util.Locale.ROOT, "%.6f", entry.getValue()));
                });
        return value.toString();
    }

    private static double squared (double x1,
                                   double y1,
                                   double x2,
                                   double y2)
    {
        final double dx = x1 - x2;
        final double dy = y1 - y2;
        return (dx * dx) + (dy * dy);
    }

    //~ Inner Classes ------------------------------------------------------------------------------

    //---------------//
    // LocationIndex //
    //---------------//
    /**
     * Index the current system by squares of side equal to the clustering radius.
     * A match must lie in the same square as the probe or one of its eight neighbors.
     * The position in the list determines both the export order and the tie break.
     */
    static class LocationIndex
    {
        private final int radius;

        private final Map<Point, List<Integer>> cells = new HashMap<>();

        final List<LocationScores> locations = new ArrayList<>();

        LocationIndex (int radius)
        {
            this.radius = radius;
        }

        //------//
        // cell //
        //------//
        private Point cell (int x,
                            int y)
        {
            return new Point(Math.floorDiv(x, radius), Math.floorDiv(y, radius));
        }

        //---------//
        // nearest //
        //---------//
        private int nearest (Point center,
                             int x,
                             int y)
        {
            int best = -1;
            double limit = (double) radius * radius;
            final Point probe = new Point();

            for (probe.x = center.x - 1; probe.x <= center.x + 1; probe.x++) {
                for (probe.y = center.y - 1; probe.y <= center.y + 1; probe.y++) {
                    final List<Integer> indices = cells.get(probe);

                    if (indices != null) {
                        for (int i : indices) {
                            final LocationScores loc = locations.get(i);
                            final double d = squared(x, y, loc.x(), loc.y());

                            // The original linear scan retained the last match at equal distance.
                            if ((d < limit) || ((d == limit) && (i > best))) {
                                best = i;
                                limit = d;
                            }
                        }
                    }
                }
            }

            return best;
        }

        //--------//
        // record //
        //--------//
        void record (int x,
                     int y,
                     Map<Shape, Double> scores)
        {
            final Point key = cell(x, y);
            final int index = nearest(key, x, y);

            if (index < 0) {
                final Map<Shape, Double> copy = new EnumMap<>(Shape.class);
                scores.forEach((shape, score) -> copy.put(shape, normalize(score)));
                cells.computeIfAbsent(key, k -> new ArrayList<>()).add(locations.size());
                locations.add(new LocationScores(x, y, copy));

                return;
            }

            final LocationScores target = locations.get(index);
            double best = 0;
            for (double value : target.scores().values()) {
                best = Math.max(best, value);
            }

            boolean move = false;
            for (Map.Entry<Shape, Double> entry : scores.entrySet()) {
                final double value = normalize(entry.getValue());
                target.scores().merge(entry.getKey(), value, Math::max);
                move |= value > best;
            }

            if (move) {
                // Keep the anchor at the strongest template match in the cluster.
                final Point previous = cell(target.x(), target.y());

                if (!key.equals(previous)) {
                    final List<Integer> indices = cells.get(previous);
                    indices.remove(Integer.valueOf(index));
                    if (indices.isEmpty()) {
                        cells.remove(previous);
                    }
                    cells.computeIfAbsent(key, k -> new ArrayList<>()).add(index);
                }

                locations.set(index, new LocationScores(x, y, target.scores()));
            }
        }
    }

    record LocationScores(int x, int y, Map<Shape, Double> scores)
    {
    }

    public record Candidate(String shape, double score)
    {
    }

    public record LocationCandidate(int x, int y, List<Candidate> candidates)
    {
    }
}
