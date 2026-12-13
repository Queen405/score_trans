//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                 B a s i c T i m e B u i l d e r                                //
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

package org.audiveris.omr.sheet.time;

import org.audiveris.omr.glyph.Grades;
import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.score.TimeRational;
import org.audiveris.omr.sheet.Picture;
import org.audiveris.omr.sheet.Staff;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sig.GradeUtil;
import org.audiveris.omr.sig.inter.AbstractTimeInter;
import org.audiveris.omr.sig.inter.BarlineInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.TimeNumberInter;
import org.audiveris.omr.sig.inter.TimeWholeInter;
import org.audiveris.omr.sig.relation.TimeTopBottomRelation;
import static org.audiveris.omr.util.HorizontalSide.RIGHT;
import org.audiveris.omr.util.VerticalSide;

import ij.process.ByteProcessor;

import java.awt.Rectangle;
import java.util.List;

/**
 * A subclass of TimeBuilder specifically meant for extraction outside system header,
 * further down in the system measures.
 * <p>
 * Symbol extraction has already been performed, so time-signature shaped symbols are now
 * checked for consistency across all staves of the containing system.
 *
 * @author Hervé Bitteur
 */
public class BasicTimeBuilder
        extends TimeBuilder
{
    //~ Constructors -------------------------------------------------------------------------------

    /**
     * Creates a new <code>BasicTimeBuilder</code> object.
     *
     * @param staff  underlying staff
     * @param column containing time column
     */
    public BasicTimeBuilder (Staff staff,
                             BasicTimeColumn column)
    {
        super(staff, column);
    }

    //~ Methods ------------------------------------------------------------------------------------

    @Override
    public void cleanup ()
    {
        throw new UnsupportedOperationException("Not supported yet.");
    }

    @Override
    protected void findCandidates ()
    {
        // For time symbols found (whole or half), pitch is correct, but abscissa is random
        // For now, at staff level, we can only check that nums & dens are x-compatible
        BasicTimeColumn basicColumn = (BasicTimeColumn) column;

        for (Inter inter : basicColumn.timeSet) {
            if (inter.getStaff() == staff) {
                if (inter instanceof TimeWholeInter) {
                    wholes.add(inter);
                } else if (inter instanceof TimeNumberInter) {
                    TimeNumberInter number = (TimeNumberInter) inter;
                    VerticalSide side = number.getSide();

                    if (side == VerticalSide.TOP) {
                        nums.add(inter);
                    } else {
                        dens.add(inter);
                    }
                }
            }
        }
    }

    //~ Static Methods -----------------------------------------------------------------------------

    //--------------//
    // isBetterPair //
    //--------------//
    /**
     * Check whether two aligned digits account for the vertical stroke better than a bar.
     *
     * @param top    proposed numerator
     * @param bottom proposed denominator
     * @param bar    competing barline
     * @param params staff-specific dimensions
     * @return true if both digits are supported and their pair outranks the bar
     */
    static boolean isBetterPair (TimeNumberInter top,
                                 TimeNumberInter bottom,
                                 BarlineInter bar,
                                 Parameters params)
    {
        if ((top == null) || (bottom == null) || (top.getSide() != VerticalSide.TOP)
                || (bottom.getSide() != VerticalSide.BOTTOM)
                || !AbstractTimeInter.isSupported(
                        new TimeRational(top.getValue(), bottom.getValue()))) {
            return false;
        }

        final Rectangle upper = top.getBounds();
        final Rectangle lower = bottom.getBounds();
        final int x = bar.getCenter().x;

        return upper.contains(x, top.getCenter().y) && lower.contains(x, bottom.getCenter().y)
                && isStrongPair(top, bottom, params, bar.getBestGrade());
    }

    //--------------//
    // isStrongPair //
    //--------------//
    /**
     * Check the alignment and mutual support of two competing time digits.
     *
     * @param top      proposed numerator
     * @param bottom   proposed denominator
     * @param params   staff-specific dimensions
     * @param minGrade grade the pair must exceed
     * @return true if both digits are reliable and the pair exceeds the given grade
     */
    static boolean isStrongPair (TimeNumberInter top,
                                 TimeNumberInter bottom,
                                 Parameters params,
                                 double minGrade)
    {
        final Rectangle upper = top.getBounds();
        final Rectangle lower = bottom.getBounds();
        if ((upper.width < params.minTimeWidth) || (lower.width < params.minTimeWidth)
                || (upper.width > params.maxTimeWidth) || (lower.width > params.maxTimeWidth)
                || (Math.abs(upper.getCenterX() - lower.getCenterX()) > params.maxInnerSpace)) {
            return false;
        }

        // Evaluate the same mutual support as the time column, without modifying the SIG.
        final TimeTopBottomRelation rel = new TimeTopBottomRelation();
        final double num = GradeUtil.contextual(
                top.getGrade(),
                GradeUtil.contributionOf(bottom.getGrade(), rel.getSourceRatio()));
        final double den = GradeUtil.contextual(
                bottom.getGrade(),
                GradeUtil.contributionOf(top.getGrade(), rel.getTargetRatio()));

        return (Math.min(num, den) >= Grades.minContextualGrade)
                && (((num + den) / 2) > minGrade);
    }

    //-------------//
    // lookupPairs //
    //-------------//
    /**
     * Recover time digits touching across the middle line, where a single compound
     * glyph may have no predefined time shape. Leave validation across staves to
     * the time column.
     *
     * @param system      containing system
     * @param bars        system barlines
     * @param chords      head chords already recognized
     * @param systemTimes (input/output) time candidates outside staff headers
     */
    public static void lookupPairs (SystemInfo system,
                                    List<Inter> bars,
                                    List<Inter> chords,
                                    List<Inter> systemTimes)
    {
        final ByteProcessor source = system.getSheet().getPicture().getSource(
                Picture.SourceKey.NO_STAFF);

        for (Inter bar : bars) {
            final Staff staff = bar.getStaff();
            if (bar.isRemoved() || !bar.isGood() || (staff == null) || staff.isTablature()
                    || (staff.getLineCount() != 5)) {
                continue;
            }

            final Rectangle line = bar.getBounds();
            final int x = line.x + line.width;
            final int size = 2 * staff.getSpecificInterline();
            if ((x < staff.getHeaderStop()) || ((x + size) > staff.getAbscissa(RIGHT))) {
                continue;
            }

            final int mid = staff.getMidLine().yAt(x);
            final Rectangle box = new Rectangle(x, mid - size, size, 2 * size);
            if ((box.x < 0) || (box.getMaxX() > source.getWidth()) || (box.y < 0)
                    || (box.getMaxY() > source.getHeight())
                    || systemTimes.stream().anyMatch(
                            t -> (t.getGrade() >= Grades.minContextualGrade)
                                    && t.getBounds().intersects(box))
                    || chords.stream().anyMatch(
                            c -> !c.isRemoved() && c.getBounds().intersects(box))) {
                continue;
            }

            final Parameters params = new Parameters(
                    system.getSheet().getScale(),
                    staff.getSpecificInterline());
            // A small gap after the bar can push the right edge of both digits out of the box.
            for (int width : new int[] { size, size + (2 * params.yMargin) }) {
                if ((width > size) && ((width + x > source.getWidth())
                        || (width + x > staff.getAbscissa(RIGHT)))) {
                    break;
                }

                final TimeNumberInter top = lookupNumber(
                        source, new Rectangle(x, mid - size, width, size), staff, params);
                if ((top == null) || (top.getSide() != VerticalSide.TOP)) {
                    break;
                }

                final TimeNumberInter bottom = lookupNumber(
                        source, new Rectangle(x, mid, width, size), staff, params);
                if ((bottom == null) || (bottom.getSide() != VerticalSide.BOTTOM)
                        || !AbstractTimeInter.isSupported(
                                new TimeRational(top.getValue(), bottom.getValue()))) {
                    break;
                }

                final boolean normal = (width == size)
                        && (((top.getGrade() + bottom.getGrade()) / 2) >= Grades.minContextualGrade);
                if (!normal && (!top.getValue().equals(bottom.getValue())
                        || !isStrongPair(top, bottom, params, Grades.minContextualGrade))) {
                    continue;
                }

                for (TimeNumberInter number : List.of(top, bottom)) {
                    system.getSig().addVertex(number);
                    systemTimes.add(number);
                }

                break;
            }
        }
    }

    //----------------//
    // replaceBarline //
    //----------------//
    /**
     * Check an isolated thick bar immediately following a measure boundary.
     * The right edges of stacked time digits can form a continuous vertical run.
     * Keep the individual digits for normal time column processing in SYMBOLS.
     *
     * @param previous preceding barline
     * @param bar      isolated barline candidate
     * @return true if the bar was replaced by two time digits
     */
    public static boolean replaceBarline (BarlineInter previous,
                                           BarlineInter bar)
    {
        final Staff staff = bar.getStaff();
        if ((bar.getShape() != Shape.THICK_BARLINE) || bar.isFrozen() || bar.isManual()
                || bar.isStaffEnd(RIGHT) || !previous.isGood() || (staff == null)
                || staff.isTablature() || (staff.getLineCount() != 5)) {
            return false;
        }

        final SystemInfo system = staff.getSystem();
        final int interline = staff.getSpecificInterline();
        final Parameters params = new Parameters(system.getSheet().getScale(), interline);
        final Rectangle line = previous.getBounds();
        final int x = line.x + line.width;
        final int dx = bar.getCenter().x - x;
        if ((x < staff.getHeaderStop()) || (dx < params.minTimeWidth)
                || (dx > params.maxFirstSpaceWidth)) {
            return false;
        }

        final int width = dx + params.maxInnerSpace;
        final int height = 2 * interline;
        final int mid = staff.getMidLine().yAt(x);
        final ByteProcessor source = system.getSheet().getPicture().getSource(
                Picture.SourceKey.NO_STAFF);
        if ((x < 0) || (x + width > source.getWidth()) || (mid < height)
                || (mid + height > source.getHeight())) {
            return false;
        }

        final TimeNumberInter top = lookupNumber(
                source, new Rectangle(x, mid - height, width, height), staff, params);
        final TimeNumberInter bottom = lookupNumber(
                source, new Rectangle(x, mid, width, height), staff, params);
        if (!isBetterPair(top, bottom, bar, params)) {
            return false;
        }

        bar.remove();
        for (TimeNumberInter number : List.of(top, bottom)) {
            number.setGlyph(system.registerGlyph(number.getGlyph(), null));
            system.getSig().addVertex(number);
        }

        return true;
    }
}
