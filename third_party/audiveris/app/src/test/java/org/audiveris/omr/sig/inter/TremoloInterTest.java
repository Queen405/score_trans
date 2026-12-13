//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                T r e m o l o I n t e r T e s t                                 //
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
import org.audiveris.omr.glyph.ShapeSet;
import org.audiveris.omr.sheet.Profiles;
import org.audiveris.omr.sheet.Scale;
import org.audiveris.omr.sig.relation.Link;
import org.audiveris.omr.sig.relation.TremoloWholeRelation;
import org.audiveris.omr.ui.Colors;

import static org.junit.Assert.*;
import org.junit.Test;

import java.awt.Rectangle;
import java.util.List;

/** Check attachment to the actual anchor, including candidates inside the search box. */
public class TremoloInterTest
{
    private final Scale scale = new Scale(
            new Scale.InterlineScale(19, 20, 21),
            new Scale.LineScale(1, 1, 2),
            null,
            null,
            null);

    private final TremoloInter tremolo = new TremoloInter(
            null,
            new Rectangle(40, 40, 20, 21),
            Shape.TREMOLO_1,
            0.8);

    @Test
    public void testOverlayColors ()
    {
        for (Shape shape : ShapeSet.Tremolos) {
            final TremoloInter stroke = new TremoloInter(shape, 0.8);
            assertEquals(Colors.SCORE_TREMOLOS, stroke.getColor());

            stroke.setAbnormal(true);
            assertEquals(Colors.INTER_ABNORMAL, stroke.getColor());
        }

        assertNotEquals(Shape.STEM.getColor(), Colors.SCORE_TREMOLOS);
        assertNotEquals(Shape.BEAM.getColor(), Colors.SCORE_TREMOLOS);
        assertNotEquals(Shape.BEAM_HOOK.getColor(), Colors.SCORE_TREMOLOS);
    }

    @Test
    public void testNearestWholeHead ()
    {
        final HeadInter far = wholeAt(77);
        final HeadInter near = wholeAt(64);
        final Link link = tremolo.lookupWholeLink(List.of(far, near), scale, Profiles.STANDARD);

        assertNotNull(link);
        assertSame(near, link.partner);
        assertTrue(((TremoloWholeRelation) link.relation).getDy() > 0);
    }

    @Test
    public void testOverlappingWholeHead ()
    {
        final Link link = tremolo.lookupWholeLink(List.of(wholeAt(48)), scale, Profiles.STANDARD);

        assertNotNull(link);
        assertEquals(0.0, ((TremoloWholeRelation) link.relation).getDy(), 1e-6);
    }

    @Test
    public void testContactWithStem ()
    {
        final StemInter stem = new StemInter(null, 0.8);
        stem.setBounds(new Rectangle(49, 10, 2, 80));

        final Link link = tremolo.lookupStemLink(List.of(stem), scale, Profiles.STANDARD);
        assertNotNull(link);
        assertSame(stem, link.partner);
    }

    @Test
    public void testRejectZeroGradeStem ()
    {
        // The right edge intersects the search box, but the stem axis lies outside the limit.
        final StemInter stem = new StemInter(null, 0.8);
        stem.setBounds(new Rectangle(42, 10, 3, 80));
        assertNull(tremolo.lookupStemLink(List.of(stem), scale, Profiles.STANDARD));
    }

    @Test
    public void testRejectOffCenterWholeHead ()
    {
        final HeadInter head = new HeadInter(
                new Rectangle(42, 64, 28, 12), Shape.WHOLE_NOTE, 0.8, null, 0.0);

        assertNull(tremolo.lookupWholeLink(List.of(head), scale, Profiles.STANDARD));
    }

    private static HeadInter wholeAt (int y)
    {
        return new HeadInter(new Rectangle(36, y, 28, 12), Shape.WHOLE_NOTE, 0.8, null, 0.0);
    }
}
