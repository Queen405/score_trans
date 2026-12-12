//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                               L e d g e r s F i l t e r T e s t                                //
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
package org.audiveris.omr.sheet.ledger;

import org.audiveris.omr.sig.inter.AbstractBeamInter;
import org.audiveris.omr.sig.inter.BeamHookInter;

import static org.junit.Assert.*;
import org.junit.Test;

import java.awt.Rectangle;
import java.awt.geom.Line2D;

/**
 * Checks ledger sections that touch a short beam interpretation.
 */
public class LedgersFilterTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testOffsetStroke ()
    {
        final BeamHookInter hook = new BeamHookInter(
                new AbstractBeamInter.Impacts(1, 1, 1, 1, 1, 1),
                new Line2D.Double(10, 35, 38, 28),
                12);
        assertTrue(hook.isGood());
        assertTrue(LedgersFilter.isLedgerCandidate(new Rectangle(17, 22, 45, 4), hook, 3));
        assertFalse(LedgersFilter.isLedgerCandidate(new Rectangle(15, 22, 45, 4), hook, 3));
        assertFalse(LedgersFilter.isLedgerCandidate(new Rectangle(15, 23, 30, 4), hook, 1));
        assertFalse(LedgersFilter.isLedgerCandidate(new Rectangle(10, 27, 45, 4), hook, 1));
        assertFalse(LedgersFilter.isLedgerCandidate(new Rectangle(10, 17, 45, 8), hook, 1));

        hook.setGrade(0.2);
        assertTrue(LedgersFilter.isLedgerCandidate(new Rectangle(15, 22, 45, 4), hook, 1));
        assertFalse(LedgersFilter.isLedgerCandidate(new Rectangle(15, 22, 45, 4), hook, 3));
    }
}
