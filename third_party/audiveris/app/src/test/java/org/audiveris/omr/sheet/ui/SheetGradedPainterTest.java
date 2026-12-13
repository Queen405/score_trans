//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                          S h e e t G r a d e d P a i n t e r T e s t                           //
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
package org.audiveris.omr.sheet.ui;

import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sig.SIGraph;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.MeasureCountInter;
import org.audiveris.omr.sig.inter.MeasureRepeatInter;
import org.audiveris.omr.sig.inter.MultipleRestInter;
import org.audiveris.omr.sig.relation.MeasureRepeatCountRelation;
import org.audiveris.omr.sig.relation.MultipleRestCountRelation;
import org.audiveris.omr.ui.Colors;

import static org.junit.Assert.*;
import org.junit.Test;

import java.util.List;

/** Check color references for digits shared by different score symbols. */
public class SheetGradedPainterTest
{
    @Test
    public void testMultipleRestCount ()
    {
        for (Shape shape : List.of(Shape.TIME_TWO, Shape.NUMBER_CUSTOM)) {
            final MultipleRestInter rest = new MultipleRestInter(0.8);
            rest.setAbnormal(false);
            final MeasureCountInter count = new MeasureCountInter(null, shape, 0.6);
            final SIGraph sig = graph(rest, count);
            sig.addEdge(rest, count, new MultipleRestCountRelation());

            assertSame(rest, SheetGradedPainter.getColorReference(count));
            assertEquals(Colors.SCORE_MULTIPLE_RESTS, rest.getColor());
            assertNotEquals(Shape.TIME_TWO.getColor(), rest.getColor());
            assertNotEquals(Shape.WHOLE_REST.getColor(), rest.getColor());

            count.setContextualGrade(0.1);
            assertSame(count, SheetGradedPainter.getColorReference(count));
        }
    }

    @Test
    public void testMeasureRepeatCount ()
    {
        final MeasureRepeatInter repeat = new MeasureRepeatInter(Shape.REPEAT_TWO_BARS, 0.8);
        final MeasureCountInter count = new MeasureCountInter(null, Shape.TIME_TWO, 0.6);
        final SIGraph sig = graph(repeat, count);
        sig.addEdge(repeat, count, new MeasureRepeatCountRelation());

        assertSame(count, SheetGradedPainter.getColorReference(count));
    }

    private static SIGraph graph (Inter sign,
                                  MeasureCountInter count)
    {
        final SIGraph sig = new SystemInfo(1, null, null).getSig();
        sig.populateAllInters(List.of(sign, count));
        sign.setSig(sig);
        count.setSig(sig);

        return sig;
    }
}
