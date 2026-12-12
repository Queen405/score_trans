//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                              B e a m G r o u p I n t e r T e s t                               //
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

import static org.junit.Assert.*;
import org.junit.Test;

import java.awt.geom.Line2D;

/**
 * Checks beam geometry used to infer the presence of small heads.
 */
public class BeamGroupInterTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testSlopingBeams ()
    {
        final BeamInter first = new BeamInter(null, new Line2D.Double(10, 20, 70, 32), 8);
        final BeamInter second = new BeamInter(null, new Line2D.Double(12, 34, 71, 46), 8);

        assertTrue(BeamGroupInter.isCuePair(first, second, 20));
        assertTrue(BeamGroupInter.isCuePair(second, first, 20));
        assertFalse(BeamGroupInter.isCuePair(first, second, 16));
        assertFalse(BeamGroupInter.isCuePair(first, first, 20));
    }

    @Test
    public void testCompetingBeams ()
    {
        final BeamInter beam = new BeamInter(null, new Line2D.Double(10, 20, 70, 20), 8);
        final Line2D parallel = new Line2D.Double(10, 34, 70, 34);

        assertTrue(BeamGroupInter.isCuePair(beam, new BeamInter(null, parallel, 8), 20));
        assertFalse(BeamGroupInter.isCuePair(beam, new BeamHookInter(null, parallel, 8), 20));
        assertFalse(BeamGroupInter.isCuePair(beam, new BeamInter(null, parallel, 11), 20));

        final BeamInter shortBeam = new BeamInter(null, new Line2D.Double(30, 34, 70, 34), 8);
        final BeamInter crossing = new BeamInter(null, new Line2D.Double(10, 34, 70, 6), 8);
        final BeamInter normal = new BeamInter(null, new Line2D.Double(10, 36, 70, 36), 8);

        assertFalse(BeamGroupInter.isCuePair(beam, shortBeam, 20));
        assertFalse(BeamGroupInter.isCuePair(beam, crossing, 20));
        assertFalse(BeamGroupInter.isCuePair(beam, normal, 20));
    }
}
