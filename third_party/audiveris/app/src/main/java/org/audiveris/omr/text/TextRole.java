//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                        T e x t R o l e                                         //
//                                                                                                //
//------------------------------------------------------------------------------------------------//
// <editor-fold defaultstate="collapsed" desc="hdr">
//
//  Copyright © Audiveris 2026. All rights reserved.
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
package org.audiveris.omr.text;

/**
 * Class <code>TextRole</code> describes the role of a piece of text (typically a sentence).
 *
 * @author Hervé Bitteur
 */
public enum TextRole
{
    /** No role known. */
    UnknownRole,
    /** (Part of) lyrics. */
    Lyrics,
    /** Chord name. */
    ChordName,
    /** Title of the opus. */
    Title,
    /** Playing instruction. */
    Direction,
    /** Number for this opus. */
    Number,
    /** Name for the part. */
    PartName,
    /** A creator (with no precise type). */
    Creator,
    /** A creator (arranger). */
    CreatorArranger,
    /** A creator (composer). */
    CreatorComposer,
    /** A creator (lyricist). */
    CreatorLyricist,
    /** Copyright notice. */
    Rights,
    /** Ending number, such as "1" or "1,2". */
    EndingNumber,
    /** Ending text, when different from number. */
    EndingText,
    /** Rehearsal mark, such as "Verse 1". */
    Rehearsal,
    /** Metronome mark, such as "quarter = value". */
    Metronome;

    //~ Methods ------------------------------------------------------------------------------------

    //-----------//
    // isCreator //
    //-----------//
    /**
     * Report whether this role is a creator role (perhaps with additional type info).
     *
     * @return true if a creator role
     */
    public boolean isCreator ()
    {
        return (this == CreatorArranger) || (this == CreatorComposer) || (this == CreatorLyricist)
                || (this == Creator);
    }
}
