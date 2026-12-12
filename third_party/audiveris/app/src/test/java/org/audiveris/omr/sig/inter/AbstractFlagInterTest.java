//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                           A b s t r a c t F l a g I n t e r T e s t                            //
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

import org.audiveris.omr.glyph.Shape;

import static org.junit.Assert.*;
import org.junit.Test;

/**
 * Checks size and grade constraints for flags on grace stems.
 */
public class AbstractFlagInterTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testGraceFlags ()
    {
        assertTrue(AbstractFlagInter.acceptsGraceStem(Shape.SMALL_FLAG, 0.3, 35, 20));
        assertTrue(AbstractFlagInter.acceptsGraceStem(Shape.FLAG_2_DOWN, 0.75, 37, 20));
        assertTrue(AbstractFlagInter.acceptsGraceStem(Shape.FLAG_2, 0.75, 38, 20));
        assertFalse(AbstractFlagInter.acceptsGraceStem(Shape.FLAG_1, 0.75, 38, 20));
        assertFalse(AbstractFlagInter.acceptsGraceStem(Shape.FLAG_2, 0.75, 56, 20));
        assertFalse(AbstractFlagInter.acceptsGraceStem(Shape.FLAG_2_DOWN, 0.2, 38, 20));
    }
}
