//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                S c a l e B u i l d e r T e s t                                 //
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
package org.audiveris.omr.sheet;

import org.audiveris.omr.math.IntegerFunction;
import org.audiveris.omr.math.Range;
import org.audiveris.omr.run.Orientation;
import org.audiveris.omr.run.RunTable;

import static org.junit.Assert.*;
import org.junit.Test;

/**
 * Checks beam height selection in the presence of competing black run lengths.
 */
public class ScaleBuilderTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testCompetingPeaks ()
    {
        final RunTable table = new RunTable(Orientation.VERTICAL, 50, 100);
        final IntegerFunction histo = new IntegerFunction(0, 15);
        histo.setValue(6, 395);
        histo.setValue(9, 393);

        assertEquals(
                9,
                ScaleBuilder.selectBeamPeak(histo, histo.getLocalMaxima(4, 14), 9, table, 15));

        // A clear majority outweighs the theoretical height.
        histo.setValue(6, 600);
        assertEquals(
                6,
                ScaleBuilder.selectBeamPeak(histo, histo.getLocalMaxima(4, 14), 9, table, 15));
    }

    @Test
    public void testOffPeakGuess ()
    {
        final RunTable table = new RunTable(Orientation.VERTICAL, 50, 100);
        final IntegerFunction histo = new IntegerFunction(0, 15);
        histo.setValue(6, 400);
        histo.setValue(9, 395);
        histo.setValue(10, 397);

        assertEquals(
                6,
                ScaleBuilder.selectBeamPeak(histo, histo.getLocalMaxima(4, 14), 9, table, 15));
    }

    @Test
    public void testStaffSpacing ()
    {
        final RunTable table = new RunTable(Orientation.VERTICAL, 50, 140);

        for (int x = 0; x < 50; x++) {
            table.addRun(x, 10, 2);
            table.addRun(x, 31, 2);
            table.addRun(x, 51, 2);
            table.addRun(x, 72, 2);
            table.addRun(x, 102, 2);
        }

        assertTrue(ScaleBuilder.hasStaffSpacing(table, new Range(21, 21, 21)));
        assertFalse(ScaleBuilder.hasStaffSpacing(table, new Range(29, 30, 31)));
    }

    @Test
    public void testTextStrokes ()
    {
        final RunTable table = new RunTable(Orientation.VERTICAL, 60, 160);
        final IntegerFunction histo = new IntegerFunction(0, 20);
        histo.setValue(8, 400);
        histo.setValue(12, 300);

        for (int x = 0; x < 60; x++) {
            table.addRun(x, 10, 8);
            table.addRun(x, 30, 12);
            table.addRun(x, 50, 12);
            table.addRun(x, 70, 12);
            table.addRun(x, 90, 12);
        }

        assertEquals(
                12,
                ScaleBuilder.selectBeamPeak(histo, histo.getLocalMaxima(6, 20), 13, table, 21));

        // A competing height with comparable horizontal support retains its lead.
        for (int x = 0; x < 60; x++) {
            table.addRun(x, 110, 8);
            table.addRun(x, 130, 8);
        }

        assertEquals(
                8,
                ScaleBuilder.selectBeamPeak(histo, histo.getLocalMaxima(6, 20), 13, table, 21));
    }
}
