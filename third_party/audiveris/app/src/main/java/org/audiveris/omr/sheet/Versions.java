//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                         V e r s i o n s                                        //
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
package org.audiveris.omr.sheet;

import org.audiveris.omr.WellKnowns;
import org.audiveris.omr.step.OmrStep;
import org.audiveris.omr.util.Version;
import org.audiveris.omr.util.Version.UpgradeVersion;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/**
 * Local version checks and upgrade rules for persisted OMR books and sheets.
 *
 * @author Hervé Bitteur
 */
public abstract class Versions
{
    /** Version of current Audiveris software. */
    public static final Version CURRENT_SOFTWARE = new Version(WellKnowns.TOOL_REF);

    /**
     * Version focused on better precision in inter geometry.
     * <ul>
     * <li>Migration from Point to Point2D for many inter segments (horizontal or vertical).
     * <li>Barline and Bracket now include staff line height.
     * <li>Related BarConnector and BracketConnector are shortened accordingly.
     * <li>Stem now uses thickness and vertical median line in lieu of top/bottom points.
     * <li>Ledger now uses thickness and horizontal median line.
     * </ul>
     */
    public static final UpgradeVersion INTER_GEOMETRY = new UpgradeVersion("5.2.1");

    /**
     * New handling of rest chords interleaved between beamed head chords.
     */
    public static final UpgradeVersion INTERLEAVED_RESTS = new UpgradeVersion("5.2.3")
    {
        @Override
        public boolean upgradeNeeded (SheetStub stub)
        {
            if (stub.getVersion().compareTo(this) >= 0) {
                return false;
            }

            // Interleaved rests are built and used starting at RHYTHMS step
            final OmrStep latestStep = stub.getLatestStep();

            return (latestStep != null) && latestStep.compareTo(OmrStep.RHYTHMS) >= 0;
        }
    };

    /**
     * New shape names and reordering, implying new glyph classifier file.
     * <ul>
     * <li>Additional shape names with no-oval head motif (diamond, triangle, circle, ...)
     * <li>Addition of grace notes down and small flag down
     * <li>Renaming of FLAG_x_DOWN as FLAG_x
     * <li>Renaming of FLAG_x_UP as FLAG_x_DOWN
     * </ul>
     */
    public static final UpgradeVersion DRUM_NOTATION = new UpgradeVersion("5.3-beta");

    //
    // NOTA: Add here below any new version for which some upgrade is necessary.
    //
    /**
     * Sequence of upgrade versions to check.
     * NOTA: This sequence must be manually updated when a new upgrade version is added above.
     */
    public static final List<UpgradeVersion> UPGRADE_VERSIONS = Arrays.asList(
            INTER_GEOMETRY,
            INTERLEAVED_RESTS,
            DRUM_NOTATION);

    private Versions ()
    {
    }

    //-------//
    // check //
    //-------//
    /**
     * Check a provided (".omr" file) version against current software version.
     *
     * @param version version to check
     * @return check result
     */
    public static CheckResult check (Version version)
    {
        if (version.major > CURRENT_SOFTWARE.major) {
            return CheckResult.PROGRAM_TOO_OLD;
        }

        if (version.major == CURRENT_SOFTWARE.major && version.minor > CURRENT_SOFTWARE.minor) {
            return CheckResult.PROGRAM_TOO_OLD;
        }

        // Compatible (though book file may be upgraded automatically)
        return CheckResult.COMPATIBLE;
    }

    //-------------//
    // getUpgrades //
    //-------------//
    /**
     * Report the sequence of upgrade versions to apply on the provided sheet version.
     *
     * @param sheetVersion current version of sheet
     * @return sequence of upgrades to perform, perhaps empty but never null
     */
    public static List<Version> getUpgrades (Version sheetVersion)
    {
        List<Version> list = null;

        for (Version v : UPGRADE_VERSIONS) {
            if (sheetVersion.compareTo(v) < 0) {
                if (list == null) {
                    list = new ArrayList<>();
                }

                list.add(v);
            }
        }

        return (list == null) ? Collections.emptyList() : list;
    }

    //-------------//
    // CheckResult //
    //-------------//
    public enum CheckResult
    {
        COMPATIBLE,
        BOOK_TOO_OLD,
        PROGRAM_TOO_OLD;
    }
}
