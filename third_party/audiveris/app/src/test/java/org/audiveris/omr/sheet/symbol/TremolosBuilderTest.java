//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                             T r e m o l o s B u i l d e r T e s t                              //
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
import org.audiveris.omr.sig.inter.StemInter;

import java.awt.Point;
import java.awt.Rectangle;

import static org.junit.Assert.*;
import org.junit.Test;

import ij.process.ByteProcessor;

/**
 * Checks tremolo measurement on the staff-free image before stem erasure.
 */
public class TremolosBuilderTest
{
    //~ Static fields/initializers -----------------------------------------------------------------

    private static final int INTERLINE = 20;

    private static final int X = 32;

    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testStrokeInk ()
    {
        final ByteProcessor image = newImage();
        for (int y : new int[] { 30, 45, 60 }) {
            addStroke(image, y);
        }
        final TremolosBuilder.Pattern pattern = TremolosBuilder.lookup(
                image, X, 10, 90, INTERLINE, false);
        final Glyph whole = pattern.strokeGlyph(image, null);
        assertTrue(whole.contains(new Point(X, 30)));
        assertTrue(whole.contains(new Point(X + 10, 43)));
        assertTrue(whole.contains(new Point(X + 13, 42)));
        assertFalse(whole.contains(new Point(X + 14, 42)));
        assertTrue(whole.contains(new Point(X - 10, 62)));
        assertFalse(whole.contains(new Point(X, 37)));
        assertFalse(whole.contains(new Point(X - 10, 24)));

        final StemInter stem = new StemInter(null, 0.8);
        stem.setBounds(new Rectangle(X - 1, 10, 3, 80));
        image.fillRect(X - 1, 10, 3, 80);
        final Glyph attached = pattern.strokeGlyph(image, stem);
        assertFalse(attached.contains(new Point(X, 45)));
        assertTrue(attached.contains(new Point(X + 5, 45)));
        assertTrue(attached.contains(new Point(X - 5, 45)));
    }

    @Test
    public void testSlantedStemExcludedFromEntireStroke ()
    {
        final ByteProcessor image = newImage();
        addStroke(image, 45);
        final TremolosBuilder.Pattern pattern = TremolosBuilder.lookup(
                image, X, 10, 90, INTERLINE, false);
        final StemInter stem = new StemInter(null, 0.8);
        stem.setBounds(new Rectangle(X - 1, 10, 3, 80));
        stem.setMedian(new Point(X - 4, 10), new Point(X + 4, 90));
        final Glyph strokes = pattern.strokeGlyph(image, stem);
        for (int y = 40; y <= 50; y++) {
            for (int x = X - 4; x <= X + 4; x++) {
                final Point p = new Point(x, y);
                assertFalse("Stem selected at " + p, stem.contains(p) && strokes.contains(p));
            }
        }
    }

    @Test
    public void testMultipleStrokes ()
    {
        final ByteProcessor image = newImage();
        image.fillRect(X - 1, 10, 3, 80);
        addStroke(image, 30);
        addStroke(image, 45);

        assertEquals(2, TremolosBuilder.lookup(image, X, 10, 90, INTERLINE, false).count());

        addStroke(image, 60);
        assertEquals(3, TremolosBuilder.lookup(image, X, 10, 90, INTERLINE, false).count());
    }

    @Test
    public void testAdjacentBeam ()
    {
        final ByteProcessor image = newImage();
        image.fillRect(X - 1, 10, 3, 80);
        addStroke(image, 30);
        image.fillRect(0, 40, image.getWidth(), 10);
        image.fillRect(0, 55, image.getWidth(), 10);

        assertEquals(1, TremolosBuilder.lookup(image, X, 10, 90, INTERLINE, true).count());
    }

    @Test
    public void testIsolatedStroke ()
    {
        final ByteProcessor image = newImage();
        addStroke(image, 45);

        assertEquals(1, TremolosBuilder.lookup(image, X, 10, 90, INTERLINE, false).count());
    }

    @Test
    public void testHorizontalRest ()
    {
        final ByteProcessor image = newImage();
        image.fillRect(X - 13, 40, 27, 11);

        assertNull(TremolosBuilder.lookup(image, X, 10, 90, INTERLINE, false));
    }

    @Test
    public void testWholeChord ()
    {
        final ByteProcessor image = newImage();
        addStroke(image, 40);
        addStroke(image, 55);
        addStroke(image, 70);

        final TremolosBuilder.Pattern pattern = TremolosBuilder.lookup(
                image, X, 25, 95, INTERLINE, false);
        assertEquals(3, pattern.count());
        assertTrue(pattern.bounds().contains(X, 55));
        assertNull(TremolosBuilder.lookup(image, 4, 10, 90, INTERLINE, false));
    }

    @Test
    public void testBeams ()
    {
        final ByteProcessor image = newImage();

        for (int x = 0; x < image.getWidth(); x++) {
            final int offset = (int) Math.rint((X - x) * 0.25);
            image.fillRect(x, 25 + offset, 1, 10);
            image.fillRect(x, 40 + offset, 1, 10);
        }

        assertNull(TremolosBuilder.lookup(image, X, 10, 90, INTERLINE, true));
    }

    //~ Static Methods -----------------------------------------------------------------------------

    //-----------//
    // addStroke //
    //-----------//
    private static void addStroke (ByteProcessor image,
                                   int center)
    {
        for (int dx = -13; dx <= 13; dx++) {
            final int y = center - (int) Math.rint(dx * 0.25);
            image.fillRect(X + dx, y - 5, 1, 11);
        }
    }

    //----------//
    // newImage //
    //----------//
    private static ByteProcessor newImage ()
    {
        final ByteProcessor image = new ByteProcessor(64, 112);
        image.setValue(255);
        image.fill();
        image.setValue(0);

        return image;
    }
}
