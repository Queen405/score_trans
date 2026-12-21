//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                  S i g R e d u c e r T e s t                                   //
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
package org.audiveris.omr.sig;

import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sig.inter.BarlineInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.StaffBarlineInter;
import org.audiveris.omr.sig.relation.Containment;
import org.audiveris.omr.sig.relation.Exclusion;

import static org.junit.Assert.*;
import org.junit.Test;

import java.awt.geom.Line2D;
import java.util.List;

/** Check that a late exclusion cannot leave a measure boundary without a grade. */
public class SigReducerTest
{
    @Test
    public void testLastBarlineStroke ()
    {
        final SIGraph sig = new SystemInfo(1, null, null).getSig();
        final StaffBarlineInter boundary = new StaffBarlineInter(Shape.DOUBLE_BARLINE, 0.6);
        final BarlineInter left = stroke(10);
        final BarlineInter right = stroke(16);
        final List<Inter> inters = List.of(boundary, left, right);
        sig.populateAllInters(inters);
        inters.forEach(inter -> inter.setSig(sig));

        assertFalse(SigReducer.isProtectedInLinks(left));
        sig.addEdge(boundary, left, new Containment());
        assertTrue(SigReducer.isProtectedInLinks(boundary));
        assertTrue(SigReducer.isProtectedInLinks(left));

        sig.addEdge(boundary, right, new Containment());
        assertFalse(SigReducer.isProtectedInLinks(left));
        boundary.removeMember(left);
        assertTrue(SigReducer.isProtectedInLinks(right));
        assertEquals(0.6, boundary.getGrade(), 1e-6);
    }

    @Test
    public void testConcurrentExclusionsPreserveOneStroke ()
    {
        final SIGraph sig = new SystemInfo(1, null, null).getSig();
        final StaffBarlineInter bar = new StaffBarlineInter(Shape.DOUBLE_BARLINE, 0.6);
        final BarlineInter left = member(bar, 10);
        final BarlineInter right = member(bar, 16);
        final BarlineInter frozen = stroke(13);
        final List<Inter> inters = List.of(bar, left, right, frozen);
        sig.populateAllInters(inters);
        inters.forEach(inter -> inter.setSig(sig));
        sig.addEdge(bar, left, new Containment());
        sig.addEdge(bar, right, new Containment());
        frozen.freeze();
        sig.insertExclusion(frozen, left, Exclusion.ExclusionCause.OVERLAP);
        sig.insertExclusion(frozen, right, Exclusion.ExclusionCause.OVERLAP);

        SigReducer.analyzeFrozenInters(sig);
        assertEquals(1, bar.getMembers().size());
        assertFalse(bar.isRemoved());
        assertFalse(frozen.isRemoved());
    }

    private static BarlineInter member (StaffBarlineInter boundary,
                                        int x)
    {
        // Exercise the graph membership change without a sheet-wide glyph index.
        return new BarlineInter(null, Shape.THIN_BARLINE, 0.6, new Line2D.Double(x, 0, x, 56), 2.0)
        {
            @Override
            public void remove (boolean extensive)
            {
                boundary.removeMember(this);
            }
        };
    }

    private static BarlineInter stroke (int x)
    {
        return new BarlineInter(null, Shape.THIN_BARLINE, 0.6, new Line2D.Double(x, 0, x, 56), 2.0);
    }
}
