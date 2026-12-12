//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                B e a m s B u i l d e r T e s t                                 //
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
package org.audiveris.omr.sheet.beam;

import static org.junit.Assert.*;
import org.junit.Test;

import ij.process.ByteProcessor;

import java.awt.geom.Line2D;

/**
 * Checks the distinction between a detached spot and a continuous beam extension.
 */
public class BeamsBuilderTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testDetachedSpot ()
    {
        final ByteProcessor image = new ByteProcessor(60, 40);
        image.setValue(255);
        image.fill();
        image.setValue(0);
        image.fillRect(0, 16, 60, 8);

        final Line2D median = new Line2D.Double(0, 20, 30, 20);
        assertFalse(BeamsBuilder.hasExtensionGap(image, median, 8, 30, 48));

        // A single broken column should not separate the two parts.
        image.setValue(255);
        image.fillRect(32, 16, 1, 8);
        assertFalse(BeamsBuilder.hasExtensionGap(image, median, 8, 30, 48));

        // A residual staff line crosses an otherwise empty gap.
        image.fillRect(33, 16, 2, 8);
        image.setValue(0);
        image.fillRect(32, 19, 3, 2);
        assertTrue(BeamsBuilder.hasExtensionGap(image, median, 8, 30, 48));
        assertTrue(BeamsBuilder.hasExtensionGap(image, median, 8, 48, 30));
    }

    @Test
    public void testSlopingExtension ()
    {
        final ByteProcessor image = new ByteProcessor(60, 60);
        image.setValue(255);
        image.fill();
        image.setValue(0);

        for (int x = 0; x < 60; x++) {
            image.fillRect(x, 10 + x / 2, 1, 8);
        }

        final Line2D median = new Line2D.Double(0, 14, 30, 29);
        assertFalse(BeamsBuilder.hasExtensionGap(image, median, 8, 30, 55));
    }
}
