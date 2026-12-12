//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                   R e s t I n t e r T e s t                                    //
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
package org.audiveris.omr.sig.inter;

import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.run.Orientation;
import org.audiveris.omr.run.RunTable;
import org.audiveris.omr.sheet.Scale;

import static org.junit.Assert.*;
import org.junit.Test;

import java.awt.Rectangle;

/**
 * Checks rectangular rests and detached tremolo strokes near whole chords.
 */
public class RestInterTest
{
    //~ Static fields/initializers -----------------------------------------------------------------

    private static final Scale scale = new Scale(
            new Scale.InterlineScale(14, 15, 16),
            new Scale.LineScale(1, 1, 2),
            null,
            null,
            null);

    private static final Rectangle chord = new Rectangle(10, 10, 30, 16);

    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testAlignedRest ()
    {
        final Glyph rest = strokeOf(15, 45, 0);
        assertFalse(RestInter.isTremoloStroke(rest, chord, scale, 0, 0));
    }

    @Test
    public void testDetachedStrokes ()
    {
        assertTrue(RestInter.isTremoloStroke(strokeOf(15, 36, 5), chord, scale, 0, 0));
        assertTrue(RestInter.isTremoloStroke(strokeOf(15, 59, 5), chord, scale, 0, 0));
        assertFalse(RestInter.isTremoloStroke(strokeOf(15, 92, 5), chord, scale, 0, 0));
        assertFalse(RestInter.isTremoloStroke(strokeOf(35, 36, 5), chord, scale, 0, 0));
    }

    @Test
    public void testStemFragment ()
    {
        final Rectangle stem = new Rectangle(25, 10, 1, 60);
        assertTrue(RestInter.touchesStem(new Rectangle(16, 25, 9, 21), stem, 2));
        assertTrue(RestInter.touchesStem(new Rectangle(27, 25, 9, 21), stem, 2));
        assertFalse(RestInter.touchesStem(new Rectangle(31, 25, 9, 21), stem, 2));
        assertFalse(RestInter.touchesStem(new Rectangle(16, 62, 9, 21), stem, 2));
    }

    //~ Static Methods -----------------------------------------------------------------------------

    //----------//
    // strokeOf //
    //----------//
    private static Glyph strokeOf (int left,
                                   int top,
                                   int rise)
    {
        final int width = 20;
        final int height = 8;
        final RunTable table = new RunTable(Orientation.VERTICAL, width, height + rise);

        for (int x = 0; x < width; x++) {
            table.addRun(x, rise - ((rise * x) / (width - 1)), height);
        }

        return new Glyph(left, top, table);
    }
}
