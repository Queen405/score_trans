//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                            N o t e H e a d s B u i l d e r T e s t                             //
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
package org.audiveris.omr.sheet.note;

import org.audiveris.omr.image.ChamferDistance;
import org.audiveris.omr.image.DistanceTable;

import static org.junit.Assert.*;
import org.junit.Test;

import ij.process.ByteProcessor;

import java.awt.Rectangle;

/**
 * Checks the template positions and stroke tests used by {@link NoteHeadsBuilder}.
 */
public class NoteHeadsBuilderTest
{
    //~ Static fields/initializers -----------------------------------------------------------------

    private static final int INTERLINE = 15;

    private static final Rectangle BOX = new Rectangle(10, 12, 20, 16);

    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testLineOffsets ()
    {
        assertArrayEquals(new int[] { 0, -1 }, NoteHeadsBuilder.computeLineOffsets(2));
        assertArrayEquals(new int[] { 0, -1, 1 }, NoteHeadsBuilder.computeLineOffsets(3));
        assertArrayEquals(new int[] { 0, -1, 1, -2, 2 }, NoteHeadsBuilder.computeLineOffsets(5));
    }

    @Test
    public void testCrossArms ()
    {
        final Rectangle box = new Rectangle(0, 0, 20, 20);
        final DistanceTable table = new DistanceTable.Short(20, 20, 3);
        table.fill(3);

        for (int y = 0; y < 20; y++) {
            for (int x = 0; x < 20; x++) {
                if ((Math.abs(x - y) < 2) || (Math.abs(x + y - 19) < 2)) {
                    table.setValue(x, y, 0);
                }
            }
        }
        assertTrue(NoteHeadsBuilder.hasCrossArms(table, box));

        // A neutralized staff line through the center should not hide the cross.
        for (int x = 0; x < 20; x++) {
            table.setValue(x, 10, ChamferDistance.VALUE_UNKNOWN);
        }
        assertTrue(NoteHeadsBuilder.hasCrossArms(table, box));

        // Solid ink covers the arms as well as the gaps.
        table.fill(0);
        assertFalse(NoteHeadsBuilder.hasCrossArms(table, box));
        table.fill(ChamferDistance.VALUE_UNKNOWN);
        table.setValue(0, 0, 0);
        table.setValue(0, 10, 3);
        assertFalse(NoteHeadsBuilder.hasCrossArms(table, box));
    }

    @Test
    public void testStackedDigits ()
    {
        final Rectangle box = new Rectangle(2, 0, 20, 40);
        final DistanceTable table = new DistanceTable.Short(24, 40, 3);
        table.fill(3);

        for (int y = 0; y < 40; y++) {
            table.setValue(3, y, 0);
        }
        assertFalse(NoteHeadsBuilder.hasStackedDigits(table, box));

        for (int y = 0; y < 40; y++) {
            for (int x = 7; x < 17; x++) {
                table.setValue(x, y, 0);
            }
        }
        assertTrue(NoteHeadsBuilder.hasStackedDigits(table, box));

        box.translate(10, 0);
        assertFalse(NoteHeadsBuilder.hasStackedDigits(table, box));
    }

    @Test
    public void testSharpStrokes ()
    {
        final ByteProcessor image = new ByteProcessor(40, 40);
        image.setValue(255);
        image.fill();
        image.setValue(0);
        image.fillRect(15, 2, 3, 36);
        image.fillRect(12, 13, 16, 4);
        image.fillRect(12, 23, 16, 4);

        // A single thick stroke cannot establish a sharp.
        assertFalse(NoteHeadsBuilder.hasSharpStrokes(image, BOX, INTERLINE));

        image.fillRect(23, 2, 2, 36);
        assertTrue(NoteHeadsBuilder.hasSharpStrokes(image, BOX, INTERLINE));
    }

    @Test
    public void testStaggeredSharpStrokes ()
    {
        final ByteProcessor image = new ByteProcessor(50, 80);
        image.setValue(255);
        image.fill();
        image.setValue(0);
        image.fillRect(16, 31, 2, 52);
        image.fillRect(26, 2, 2, 42);

        assertTrue(NoteHeadsBuilder.hasSharpStrokes(image, new Rectangle(8, 24, 28, 22), 20));
    }

    @Test
    public void testChord ()
    {
        final ByteProcessor image = new ByteProcessor(40, 40);
        image.setValue(255);
        image.fill();
        image.setValue(0);
        image.fillRect(10, 12, 20, 16);
        image.fillRect(10, 2, 2, 36);
        image.fillRect(28, 2, 2, 36);

        // Stems can extend past both sides of a shared head.
        assertFalse(NoteHeadsBuilder.hasSharpStrokes(image, BOX, INTERLINE));
    }
}
