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

import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sheet.rhythm.MeasureStack;

import static org.junit.Assert.assertEquals;
import org.junit.Test;

import java.util.List;

public class ScoreTransHitGeometryTest
{
    @Test
    public void testOrdinalAfterExpandedRest ()
    {
        final SystemInfo system = new SystemInfo(1, null, null);
        final MeasureStack rest = new MeasureStack(system) {
            @Override
            public Integer getMultipleMeasureCount ()
            {
                return 7;
            }
        };
        rest.setMultiRest();
        final MeasureStack cautionary = new MeasureStack(system);
        cautionary.setCautionary();
        final MeasureStack next = new MeasureStack(system);
        system.addStack(rest);
        system.addStack(cautionary);
        system.addStack(next);

        final Page page = new Page(null, 1, 1) {
            @Override
            public List<SystemInfo> getSystems ()
            {
                return List.of(system);
            }
        };
        assertEquals(1, ScoreTransHitGeometry.exportOrdinal(page, rest));
        assertEquals(0, ScoreTransHitGeometry.exportOrdinal(page, cautionary));
        assertEquals(8, ScoreTransHitGeometry.exportOrdinal(page, next));
    }
}
