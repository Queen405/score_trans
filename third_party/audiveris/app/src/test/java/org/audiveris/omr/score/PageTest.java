//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                        P a g e T e s t                                         //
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

import org.audiveris.omr.math.Rational;

import static org.junit.Assert.*;
import org.junit.Test;

import java.util.List;

/**
 * Checks the duration unit used for MusicXML divisions.
 */
public class PageTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testLongDurations ()
    {
        assertEquals(4, Page.durationDivisorOf(List.of()));
        assertEquals(4, Page.durationDivisorOf(List.of(new Rational(1, 1))));
        assertEquals(4, Page.durationDivisorOf(List.of(Rational.HALF, new Rational(3, 2))));
    }

    @Test
    public void testMixedDurations ()
    {
        assertEquals(12, Page.durationDivisorOf(List.of(new Rational(1, 3))));
        assertEquals(24, Page.durationDivisorOf(List.of(new Rational(1, 6), new Rational(3, 8))));
    }
}
