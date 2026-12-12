//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                              T i m e W h o l e I n t e r T e s t                               //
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
import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.run.Orientation;
import org.audiveris.omr.run.RunTable;
import org.audiveris.omr.score.TimeRational;
import org.audiveris.omr.sheet.Staff;

import static org.junit.Assert.*;
import org.junit.Test;

import java.util.Collections;

/**
 * Checks numeric time signatures on a standard staff.
 */
public class TimeWholeInterTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testFourEighths ()
    {
        assertTrue(AbstractTimeInter.isSupported(new TimeRational(4, 8)));
        assertFalse(AbstractTimeInter.isSupported(new TimeRational(4, 3)));
    }

    @Test
    public void testShortStrokes ()
    {
        final Staff staff = new Staff(1, 0, 500, 20, Collections.nCopies(5, null));
        final RunTable strokes = new RunTable(Orientation.VERTICAL, 24, 33);
        strokes.addRun(12, 0, 33);
        final Glyph glyph = new Glyph(80, 10, strokes);

        assertNull(TimeWholeInter.create(glyph, Shape.TIME_THREE_FOUR, 0.68, staff));
    }
}
