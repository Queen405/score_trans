//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                             P a r t w i s e B u i l d e r T e s t                              //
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
package org.audiveris.omr.score;

import org.audiveris.omr.sig.inter.AbstractChordInter;
import org.audiveris.omr.sig.inter.HeadChordInter;

import org.audiveris.proxymusic.StartStop;

import static org.junit.Assert.*;
import org.junit.Test;

import java.util.List;

/** Check MusicXML tuplet boundaries on the first note of each chord. */
public class PartwiseBuilderTest
{
    //~ Methods ------------------------------------------------------------------------------------

    @Test
    public void testSingleChordTuplet ()
    {
        final AbstractChordInter chord = new HeadChordInter(0.8);
        assertEquals(
                List.of(StartStop.START, StartStop.STOP),
                PartwiseBuilder.tupletBoundaries(List.of(chord), chord));
    }

    @Test
    public void testTriplet ()
    {
        final AbstractChordInter first = new HeadChordInter(0.8);
        final AbstractChordInter middle = new HeadChordInter(0.8);
        final AbstractChordInter last = new HeadChordInter(0.8);
        final List<AbstractChordInter> chords = List.of(first, middle, last);

        assertEquals(List.of(StartStop.START), PartwiseBuilder.tupletBoundaries(chords, first));
        assertTrue(PartwiseBuilder.tupletBoundaries(chords, middle).isEmpty());
        assertEquals(List.of(StartStop.STOP), PartwiseBuilder.tupletBoundaries(chords, last));
    }
}
