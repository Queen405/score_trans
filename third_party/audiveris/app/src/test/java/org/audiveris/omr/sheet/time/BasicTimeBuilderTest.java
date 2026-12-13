//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                            B a s i c T i m e B u i l d e r T e s t                             //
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

import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.sheet.Scale;
import org.audiveris.omr.sig.inter.BarlineInter;
import org.audiveris.omr.sig.inter.TimeNumberInter;
import org.audiveris.omr.util.VerticalSide;

import static org.junit.Assert.*;
import org.junit.Test;

import java.awt.Rectangle;
import java.awt.geom.Line2D;

/** Check a thick vertical stroke running through two adjacent time digits. */
public class BasicTimeBuilderTest
{
    private final Scale scale = new Scale(
            new Scale.InterlineScale(13, 14, 15),
            new Scale.LineScale(1, 2, 3),
            null,
            null,
            null);

    private final TimeBuilder.Parameters params = new TimeBuilder.Parameters(scale, 14);

    private final BarlineInter bar = new BarlineInter(
            null,
            Shape.THICK_BARLINE,
            0.61,
            new Line2D.Double(25, 0, 25, 56),
            7.0);

    @Test
    public void testStackedDigits ()
    {
        final TimeNumberInter top = digit(Shape.TIME_NINE, 0.32, VerticalSide.TOP);
        final TimeNumberInter bottom = digit(Shape.TIME_EIGHT, 0.53, VerticalSide.BOTTOM);
        assertTrue(BasicTimeBuilder.isBetterPair(top, bottom, bar, params));

        bar.setGrade(0.8);
        assertFalse(BasicTimeBuilder.isBetterPair(top, bottom, bar, params));
    }

    @Test
    public void testRepeatedDigits ()
    {
        final TimeNumberInter top = digit(Shape.TIME_FOUR, 0.33, VerticalSide.TOP);
        final TimeNumberInter bottom = digit(Shape.TIME_FOUR, 0.46, VerticalSide.BOTTOM);
        assertTrue(BasicTimeBuilder.isStrongPair(top, bottom, params, 0.5));

        bottom.setBounds(new Rectangle(20, 29, 22, 26));
        assertFalse(BasicTimeBuilder.isStrongPair(top, bottom, params, 0.5));
        bottom.setBounds(new Rectangle(8, 29, 22, 26));
        bottom.setGrade(0.1);
        assertFalse(BasicTimeBuilder.isStrongPair(top, bottom, params, 0.5));
    }

    @Test
    public void testRejectUnrelatedSymbols ()
    {
        final TimeNumberInter top = digit(Shape.TIME_NINE, 0.7, VerticalSide.TOP);
        final TimeNumberInter bottom = digit(Shape.TIME_EIGHT, 0.7, VerticalSide.BOTTOM);
        assertFalse(BasicTimeBuilder.isBetterPair(top, null, bar, params));
        assertFalse(BasicTimeBuilder.isBetterPair(bottom, top, bar, params));
        assertFalse(BasicTimeBuilder.isBetterPair(
                top, digit(Shape.TIME_THREE, 0.7, VerticalSide.BOTTOM), bar, params));

        bottom.setBounds(new Rectangle(0, 29, 20, 26));
        assertFalse(BasicTimeBuilder.isBetterPair(top, bottom, bar, params));
        bottom.setBounds(new Rectangle(22, 29, 7, 26));
        assertFalse(BasicTimeBuilder.isBetterPair(top, bottom, bar, params));
    }

    private static TimeNumberInter digit (Shape shape,
                                          double grade,
                                          VerticalSide side)
    {
        final TimeNumberInter digit = new TimeNumberInter(null, shape, grade, side);
        digit.setBounds(new Rectangle(8, (side == VerticalSide.TOP) ? 1 : 29, 22, 26));

        return digit;
    }
}
