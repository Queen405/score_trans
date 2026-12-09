//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                      P r e f e r e n c e s                                     //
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
package org.audiveris.omr.ui.action;

import org.audiveris.omr.constant.Constant;

/** Configuration flags shared by recognition and sheet diagnostics. */
public final class Preferences
{
    private Preferences ()
    {
    }

    public static enum Topic
    {
        // Standard
        SWAPPED_SHEETS(AdvancedTopics.constants.swapProcessedSheets),
        PARALLEL_SYSTEMS(AdvancedTopics.constants.processSystemsInParallel),
        MULTIPLE_DELETE(AdvancedTopics.constants.multipleDelete),

        // Advanced
        SAMPLES(AdvancedTopics.constants.useSamples),
        ANNOTATIONS(AdvancedTopics.constants.useAnnotations),
        PLOTS(AdvancedTopics.constants.usePlots),
        SPECIFIC_VIEWS(AdvancedTopics.constants.useSpecificViews),
        SPECIFIC_ITEMS(AdvancedTopics.constants.useSpecificItems),
        DEBUG(AdvancedTopics.constants.useDebug);

        /** Underlying constant. */
        private final Constant.Boolean constant;

        Topic (Constant.Boolean constant)
        {
            this.constant = constant;
        }

        public boolean isSet ()
        {
            return constant.isSet();
        }
    }
}
