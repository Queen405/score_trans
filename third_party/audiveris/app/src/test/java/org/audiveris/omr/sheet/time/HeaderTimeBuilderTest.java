//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                           H e a d e r T i m e B u i l d e r T e s t                            //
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
package org.audiveris.omr.sheet.time;

import org.audiveris.omr.run.Orientation;
import org.audiveris.omr.run.RunTable;

import static org.junit.Assert.*;
import org.junit.Test;

/**
 * Checks the distinction between stacked digits and a chord at the staff header.
 */
public class HeaderTimeBuilderTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testVerticalContinuity ()
    {
        final RunTable table = new RunTable(Orientation.VERTICAL, 30, 56);
        table.addRun(8, 0, 27);
        table.addRun(8, 29, 27);
        table.addRun(9, 7, 42);
        assertFalse(HeaderTimeBuilder.hasLongStem(table));

        table.addRun(10, 4, 52);
        assertTrue(HeaderTimeBuilder.hasLongStem(table));
    }

    @Test
    public void testTremoloStrokes ()
    {
        final RunTable table = new RunTable(Orientation.VERTICAL, 38, 80);

        for (int x = 0; x < 38; x++) {
            table.addRun(x, 0, 19);

            if ((x >= 6) && (x < 32)) {
                table.addRun(x, 40, 9);
                table.addRun(x, 55, 9);
            }
        }

        assertFalse(HeaderTimeBuilder.hasTremoloStrokes(table));

        for (int x = 6; x < 32; x++) {
            table.addRun(x, 70, 9);
        }

        assertTrue(HeaderTimeBuilder.hasTremoloStrokes(table));
    }
}
