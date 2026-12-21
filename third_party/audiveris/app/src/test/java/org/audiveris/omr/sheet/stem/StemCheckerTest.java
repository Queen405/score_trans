//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                 S t e m C h e c k e r T e s t                                  //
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
package org.audiveris.omr.sheet.stem;

import org.audiveris.omr.sheet.Scale;
import org.audiveris.omr.sheet.Scale.StemScale;

import static org.junit.Assert.*;
import org.junit.Test;

/**
 * Checks the local width limit applied to stem sections.
 */
public class StemCheckerTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testThinStem ()
    {
        final Scale scale = new Scale();
        scale.setStemScale(new StemScale(1, 1));
        assertEquals(2, StemChecker.getMaxThickness(scale));
        assertEquals(1, scale.getMaxStem());

        scale.setStemScale(new StemScale(3, 4));
        assertEquals(4, StemChecker.getMaxThickness(scale));
    }
}
