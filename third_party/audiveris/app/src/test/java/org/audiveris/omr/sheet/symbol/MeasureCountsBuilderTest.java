//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                        M e a s u r e C o u n t s B u i l d e r T e s t                         //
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
package org.audiveris.omr.sheet.symbol;

import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.run.Orientation;
import org.audiveris.omr.run.RunTableFactory;
import org.audiveris.omr.sig.relation.MultipleRestSerifRelation;
import org.audiveris.omr.ui.symbol.MusicFamily;
import org.audiveris.omr.ui.symbol.MusicFont;

import ij.process.ByteProcessor;

import static org.junit.Assert.*;
import org.junit.Test;

import java.awt.Shape;
import java.awt.geom.Rectangle2D;
import java.util.List;

/** Check complete counts above a multiple rest, including the digits missed in isolation. */
public class MeasureCountsBuilderTest
{
    private static final int INTERLINE = 16;

    private static final MusicFamily FAMILY = MusicFamily.Bravura;

    @Test
    public void testCount ()
    {
        final Glyph two = digit(2, 10, 10);
        final Glyph seven = digit(7, 38, 10);
        final List<Glyph> digits = MeasureCountsBuilder.lookupDigits(
                List.of(seven, two), 37, 50, INTERLINE);
        assertEquals(List.of(two, seven), digits);
        assertEquals(27, MeasureCountsBuilder.readCount(digits, INTERLINE, FAMILY).value());
        assertEquals(41, read(4, 1));
        assertEquals(10, read(1, 0));
        assertEquals(176, read(1, 7, 6));
        assertEquals(9, read(9));
    }

    @Test
    public void testRejectInvalidCount ()
    {
        assertNull(MeasureCountsBuilder.readCount(List.of(digit(1, 0, 0)), INTERLINE, FAMILY));
        assertNull(MeasureCountsBuilder.readCount(
                List.of(digit(0, 0, 0), digit(2, 28, 0)), INTERLINE, FAMILY));
        assertNull(MeasureCountsBuilder.readCount(
                List.of(glyph(new ByteProcessor(26, 32), 0, 0)), INTERLINE, FAMILY));
    }

    @Test
    public void testRejectMisplacedDigits ()
    {
        final Glyph two = digit(2, 10, 10);
        assertTrue(MeasureCountsBuilder.lookupDigits(List.of(two), 37, 50, INTERLINE).isEmpty());
        assertTrue(MeasureCountsBuilder.lookupDigits(
                List.of(two, digit(7, 38, 18)), 37, 50, INTERLINE).isEmpty());
        assertTrue(MeasureCountsBuilder.lookupDigits(
                List.of(two, digit(7, 52, 10)), 44, 50, INTERLINE).isEmpty());
    }

    @Test
    public void testOverlappingDigitsDoNotMultiplyTheCount ()
    {
        // Two hypotheses on the same ink are not two adjacent digits.
        assertTrue(MeasureCountsBuilder.lookupDigits(
                List.of(digit(2, 10, 10), digit(2, 11, 10)), 24, 50, INTERLINE).isEmpty());
    }

    @Test
    public void testSerifSupport ()
    {
        assertTrue(new MultipleRestSerifRelation().getSourceRatio() > 1);
    }

    @Test
    public void testInteriorZero ()
    {
        final MusicFont font = MusicFont.getBaseFont(FAMILY, INTERLINE);
        final float one = font.layoutNumberByCode(1).getAdvance();
        final float zero = font.layoutNumberByCode(0).getAdvance();
        assertEquals(one + zero + one, font.layoutNumberByCode(101).getAdvance(), 0.1);
    }

    private static Glyph digit (int value,
                                int left,
                                int top)
    {
        final MusicFont font = MusicFont.getBaseFont(FAMILY, INTERLINE);
        final Shape outline = font.layoutNumberByCode(value).getOutline(null);
        final Rectangle2D box = outline.getBounds2D();
        final ByteProcessor buffer = new ByteProcessor(26, 32);

        for (int y = 0; y < buffer.getHeight(); y++) {
            for (int x = 0; x < buffer.getWidth(); x++) {
                final double px = box.getX() + ((x + 0.5) * box.getWidth() / buffer.getWidth());
                final double py = box.getY() + ((y + 0.5) * box.getHeight() / buffer.getHeight());
                buffer.set(x, y, outline.contains(px, py) ? 0 : 255);
            }
        }

        return glyph(buffer, left, top);
    }

    private static Glyph glyph (ByteProcessor buffer,
                                int left,
                                int top)
    {
        final RunTableFactory factory = new RunTableFactory(Orientation.VERTICAL);

        return new Glyph(left, top, factory.createTable(buffer));
    }

    private static int read (int... digits)
    {
        final List<Glyph> glyphs = java.util.Arrays.stream(digits)
                .mapToObj(value -> digit(value, 0, 0))
                .toList();

        return MeasureCountsBuilder.readCount(glyphs, INTERLINE, FAMILY).value();
    }
}
