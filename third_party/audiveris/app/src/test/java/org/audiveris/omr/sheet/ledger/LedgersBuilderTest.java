//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                              L e d g e r s B u i l d e r T e s t                               //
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
package org.audiveris.omr.sheet.ledger;

import org.audiveris.omr.sheet.Scale;
import org.audiveris.omr.sheet.Scale.InterlineScale;
import org.audiveris.omr.sheet.Scale.LineScale;

import static org.junit.Assert.*;
import org.junit.Test;

/**
 * Checks the section thickness limits used by {@link LedgersBuilder}.
 */
public class LedgersBuilderTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testSinglePixelLines ()
    {
        // At an interline of 15, a five-pixel ledger is possible, a six-pixel one is not.
        assertEquals(5, LedgersBuilder.getMaxThickness(scaleOf(15, 1)));
        assertEquals(4, LedgersBuilder.getMaxThickness(scaleOf(12, 1)));
    }

    @Test
    public void testThickerLines ()
    {
        // The smaller of the line and interline limits still applies.
        assertEquals(6, LedgersBuilder.getMaxThickness(scaleOf(24, 2)));
        assertEquals(8, LedgersBuilder.getMaxThickness(scaleOf(20, 3)));
    }

    //~ Static Methods -----------------------------------------------------------------------------

    //---------//
    // scaleOf //
    //---------//
    private static Scale scaleOf (int interline,
                                  int thickness)
    {
        return new Scale(
                new InterlineScale(interline, interline, interline),
                new LineScale(thickness, thickness, thickness),
                null,
                null,
                null);
    }
}
