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

import org.audiveris.omr.classifier.Evaluation;
import org.audiveris.omr.classifier.ShapeClassifier;
import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.glyph.Grades;
import org.audiveris.omr.run.Orientation;
import org.audiveris.omr.run.RunTable;
import org.audiveris.omr.run.RunTableFactory;
import org.audiveris.omr.score.TimeRational;
import org.audiveris.omr.sheet.Picture;
import org.audiveris.omr.sheet.Staff;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sig.inter.AbstractTimeInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.TimeNumberInter;
import org.audiveris.omr.sig.inter.TimeWholeInter;
import static org.audiveris.omr.util.HorizontalSide.RIGHT;
import org.audiveris.omr.util.VerticalSide;

import ij.process.ByteProcessor;

import java.awt.Point;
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
    // lookupNumber //
    //--------------//
    /**
     * Look for a single time number in one half of the staff.
     *
     * @param source staff-free image
     * @param box    area to inspect
     * @param staff  related staff
     * @param params staff-specific dimensions
     * @return the number if confidently identified
     */
    private static TimeNumberInter lookupNumber (ByteProcessor source,
                                                 Rectangle box,
                                                 Staff staff,
                                                 Parameters params)
    {
        final int interline = staff.getSpecificInterline();
        // Leave the same vertical margin as in header time recognition.
        box.grow(0, -params.yMargin);
        final RunTable runs = new RunTableFactory(Orientation.VERTICAL).createTable(source, box);
        if (runs.getWeight() < params.minHalfTimeWeight) {
            return null;
        }

        final Point offset = new Point();
        final RunTable table = runs.trim(offset);
        final Glyph glyph = new Glyph(box.x + offset.x, box.y + offset.y, table);
        final Evaluation[] evals = ShapeClassifier.getInstance().evaluate(
                glyph,
                interline,
                1,
                Grades.timeMinGrade / Grades.intrinsicRatio,
                null);

        if ((evals.length == 0) || !halfShapes.contains(evals[0].shape)) {
            return null;
        }

        final Evaluation best = evals[0];
        return TimeNumberInter.create(glyph, best.shape, Grades.intrinsicRatio * best.grade, staff);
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
            final TimeNumberInter top = lookupNumber(
                    source,
                    new Rectangle(x, mid - size, size, size),
                    staff,
                    params);
            if (top == null) {
                continue;
            }

            final TimeNumberInter bottom = lookupNumber(
                    source,
                    new Rectangle(x, mid, size, size),
                    staff,
                    params);
            // The split can clip one digit. Require good evidence for the pair as a whole.
            if ((bottom != null) && (top.getSide() == VerticalSide.TOP)
                    && (bottom.getSide() == VerticalSide.BOTTOM)
                    && (((top.getGrade() + bottom.getGrade()) / 2) >= Grades.minContextualGrade)
                    && AbstractTimeInter.isSupported(
                            new TimeRational(top.getValue(), bottom.getValue()))) {
                for (TimeNumberInter number : List.of(top, bottom)) {
                    system.getSig().addVertex(number);
                    systemTimes.add(number);
                }
            }
        }
    }
}
