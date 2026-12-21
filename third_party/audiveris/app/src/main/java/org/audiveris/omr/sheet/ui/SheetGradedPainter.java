//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                               S h e e t G r a d e d P a i n t e r                              //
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
//------------------------------------------------------------------------------------------------//
// Modified by Score Trans on 2026-12-12: see third_party/audiveris/MODIFICATIONS.md.
// This file remains part of Audiveris and is licensed under AGPL-3.0-or-later.
//------------------------------------------------------------------------------------------------//

package org.audiveris.omr.sheet.ui;

import org.audiveris.omr.sheet.Sheet;
import org.audiveris.omr.sheet.rhythm.Voice;
import org.audiveris.omr.sheet.rhythm.Voices;
import org.audiveris.omr.sig.SIGraph;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.MeasureCountInter;
import org.audiveris.omr.sig.relation.MultipleRestCountRelation;
import org.audiveris.omr.sig.relation.Relation;
import org.audiveris.omr.ui.Colors;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.awt.Color;
import java.awt.Graphics;

/**
 * Class <code>SheetGradedPainter</code> paints a sheet using shape-based colors and
 * grade-based opacity.
 *
 * @author Hervé Bitteur
 */
public class SheetGradedPainter
        extends SheetPainter
{
    //~ Static fields/initializers -----------------------------------------------------------------

    private static final Logger logger = LoggerFactory.getLogger(SheetGradedPainter.class);

    //~ Instance fields ----------------------------------------------------------------------------

    private final boolean withTranslucency;

    //~ Constructors -------------------------------------------------------------------------------

    /**
     * Creates a new <code>SheetGradedPainter</code> object.
     *
     * @param sheet            the sheet to paint
     * @param g                Graphic context
     * @param withVoices       true to paint voices with different colors
     * @param withJumbos       true to paint dots in jumbo mode
     * @param withTranslucency true for translucency
     */
    public SheetGradedPainter (Sheet sheet,
                               Graphics g,
                               boolean withVoices,
                               boolean withJumbos,
                               boolean withTranslucency)
    {
        super(sheet, g, withVoices, withJumbos);

        this.withTranslucency = withTranslucency;
    }

    //~ Methods ------------------------------------------------------------------------------------

    //---------------//
    // getSigPainter //
    //---------------//
    @Override
    protected SigPainter getSigPainter ()
    {
        return new GradedSigPainter();
    }

    //~ Static Methods -----------------------------------------------------------------------------

    //-------------------//
    // getColorReference //
    //-------------------//
    /**
     * Use the same color and opacity for a multiple rest and its count.
     * Other numbers, including measure repeat counts, retain their own color.
     *
     * @param inter the interpretation to paint
     * @return the interpretation providing the color and grade
     */
    static Inter getColorReference (Inter inter)
    {
        if (inter instanceof MeasureCountInter && !inter.isAbnormal()
                && (inter.getColor() != Colors.INTER_WEAK)) {
            final SIGraph sig = inter.getSig();

            if (sig != null) {
                for (Relation rel : sig.getRelations(inter, MultipleRestCountRelation.class)) {
                    return sig.getOppositeInter(inter, rel);
                }
            }
        }

        return inter;
    }

    //~ Inner Classes ------------------------------------------------------------------------------

    //------------------//
    // GradedSigPainter //
    //------------------//
    private class GradedSigPainter
            extends SigPainter
    {
        //----------//
        // setColor //
        //----------//
        /**
         * Use color that depends on shape with an alpha value that depends on
         * interpretation grade.
         *
         * @param inter the interpretation to colorize
         */
        @Override
        protected void setColor (Inter inter)
        {
            if (isJumboColored(inter)) {
                g.setColor(Colors.INTER_JUMBO);
                return;
            }

            // Shape-based color (or red if abnormal)
            final Inter colorRef = getColorReference(inter);
            Color base = colorRef.getColor();

            // Voice-based color?
            if (!inter.isAbnormal() && withVoices) {
                final Voice voice = inter.getVoice();

                if (voice != null) {
                    base = Voices.colorOf(voice);
                }
            }

            if (base == null) {
                base = Color.BLACK;
            }

            final Color color;

            // Should we use translucency?
            if (withTranslucency) {
                // Prefer contextual grade over intrinsic grade when available
                final double grade = colorRef.getBestGrade();

                // Alpha value [0 .. 255] is derived from grade [0.0 .. 1.0]
                final int alpha = Math.min(255, Math.max(0, (int) Math.rint(255 * grade)));

                color = new Color(base.getRed(), base.getGreen(), base.getBlue(), alpha);
            } else {
                color = base;
            }

            g.setColor(color);
        }

        @Override
        protected boolean splitMirrors ()
        {
            return viewParams.isVoicePainting();
        }
    }
}
