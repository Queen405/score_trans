//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                 S c o r e T r a n s C a n d i d a t e R e g i s t r y T e s t                  //
//                                                                                                //
//------------------------------------------------------------------------------------------------//
// <editor-fold defaultstate="collapsed" desc="hdr">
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
// </editor-fold>
package org.audiveris.omr.score;

import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.score.ScoreTransCandidateRegistry.LocationIndex;
import org.audiveris.omr.score.ScoreTransCandidateRegistry.LocationScores;
import org.audiveris.omr.sig.inter.TimePairInter;

import static org.junit.Assert.*;
import org.junit.Test;

import java.util.ArrayList;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Random;

/**
 * Checks that spatial indexing preserves note candidate clustering and order.
 */
public class ScoreTransCandidateRegistryTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testStackedTimeCandidates ()
    {
        final TimePairInter pair = new TimePairInter(new TimeRational(4, 8), 0.8);
        assertEquals("TIME_FOUR_EIGHT", ScoreTransCandidates.shapeForInter(pair));
        assertTrue(ScoreTransCandidates.isSupportedCandidate("time-whole", "TIME_FOUR_EIGHT"));
        assertTrue(ScoreTransCandidates.isSupportedCandidate("time-whole", "TIME_NINE_EIGHT"));
        assertTrue(ScoreTransCandidates.isSupportedCandidate("time-whole", "COMMON_TIME"));
        assertFalse(ScoreTransCandidates.isSupportedCandidate("time-whole", "TIME_CUSTOM"));
    }

    @Test
    public void testInterleavedSystems ()
    {
        final ScoreTransCandidateRegistry first = new ScoreTransCandidateRegistry(12);
        final ScoreTransCandidateRegistry second = new ScoreTransCandidateRegistry(12);
        first.record(10, 50, Map.of(Shape.WHOLE_NOTE, 0.8));
        second.record(10, 52, Map.of(Shape.NOTEHEAD_VOID, 0.6));
        final List<String> finished = second.encodedLocations();
        first.record(30, 50, Map.of(Shape.NOTEHEAD_BLACK, 0.5));

        final var locations = ScoreTransCandidateRegistry.locations(first.encodedLocations());
        assertEquals(2, locations.size());
        assertEquals("WHOLE_NOTE", locations.get(0).candidates().get(0).shape());
        assertEquals("NOTEHEAD_BLACK", locations.get(1).candidates().get(0).shape());
        assertEquals(1, finished.size());
        assertEquals("NOTEHEAD_VOID", ScoreTransCandidateRegistry.locations(finished)
                .get(0).candidates().get(0).shape());
    }

    @Test
    public void testClosestTie ()
    {
        final LocationIndex index = new LocationIndex(5);
        index.record(10, 5, Map.of(Shape.WHOLE_NOTE, 0.6));
        index.record(0, 5, Map.of(Shape.NOTEHEAD_VOID, 0.5));
        index.record(5, 5, Map.of(Shape.WHOLE_NOTE, 0.9));

        // Ties go to the last inserted location, irrespective of bucket order.
        assertEquals(2, index.locations.size());
        assertEquals(10, index.locations.get(0).x());
        assertEquals(5, index.locations.get(1).x());
        assertEquals(2, index.locations.get(1).scores().size());
    }

    @Test
    public void testMovingAnchor ()
    {
        final LocationIndex index = new LocationIndex(5);
        index.record(-1, 0, Map.of(Shape.WHOLE_NOTE, 0.1));
        index.record(2, 4, Map.of(Shape.WHOLE_NOTE, 0.2));
        index.record(7, 4, Map.of(Shape.WHOLE_NOTE, 0.3));
        index.record(12, 4, Map.of(Shape.WHOLE_NOTE, 0.3));

        assertEquals(1, index.locations.size());
        assertEquals(7, index.locations.get(0).x());
    }

    @Test
    public void testScanOrder ()
    {
        final int radius = 7;
        final Random random = new Random(1234);
        final LocationIndex index = new LocationIndex(radius);
        final List<LocationScores> expected = new ArrayList<>();

        for (int n = 0; n < 3000; n++) {
            final int x = random.nextInt(320) - 20;
            final int y = random.nextInt(180) - 10;
            final double score = random.nextInt(11) / 10.0;
            final Shape shape = random.nextBoolean() ? Shape.NOTEHEAD_BLACK : Shape.WHOLE_NOTE;
            index.record(x, y, Map.of(shape, score));

            // Compare to a full nearest-neighbor search.
            int best = -1;
            int limit = radius * radius;

            for (int i = 0; i < expected.size(); i++) {
                final LocationScores location = expected.get(i);
                final int dx = location.x() - x;
                final int dy = location.y() - y;
                final int distance = (dx * dx) + (dy * dy);

                if (distance <= limit) {
                    best = i;
                    limit = distance;
                }
            }

            if (best < 0) {
                expected.add(new LocationScores(x, y, new EnumMap<>(Map.of(shape, score))));
            } else {
                final Map<Shape, Double> scores = expected.get(best).scores();
                if (scores.values().stream().allMatch(value -> value < score)) {
                    expected.set(best, new LocationScores(x, y, scores));
                }
                scores.merge(shape, score, Math::max);
            }
        }

        assertEquals(expected, index.locations);
    }
}
