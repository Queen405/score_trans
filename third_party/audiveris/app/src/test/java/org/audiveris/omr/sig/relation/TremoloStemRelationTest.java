//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                         T r e m o l o S t e m R e l a t i o n T e s t                          //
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
package org.audiveris.omr.sig.relation;

import org.audiveris.omr.sheet.Profiles;

import static org.junit.Assert.*;
import org.junit.Test;

/**
 * Checks the zero vertical tolerance of a stemmed tremolo.
 */
public class TremoloStemRelationTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testContact ()
    {
        final TremoloStemRelation relation = new TremoloStemRelation();
        relation.setInOutGaps(0, 0, Profiles.STANDARD);
        assertEquals(1, relation.getGrade(), 1e-6);

        relation.setInOutGaps(0.1, 0, Profiles.STANDARD);
        assertTrue((relation.getGrade() > 0) && (relation.getGrade() < 1));

        relation.setInOutGaps(0, 0.1, Profiles.STANDARD);
        assertEquals(0, relation.getGrade(), 1e-6);
    }
}
