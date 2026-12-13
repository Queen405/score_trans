//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                            M e a s u r e C o u n t s B u i l d e r                             //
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
package org.audiveris.omr.sheet.symbol;

import org.audiveris.omr.constant.Constant;
import org.audiveris.omr.constant.ConstantSet;
import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.glyph.GlyphFactory;
import org.audiveris.omr.glyph.GlyphGroup;
import org.audiveris.omr.glyph.Glyphs;
import org.audiveris.omr.glyph.Grades;
import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.sheet.Scale;
import org.audiveris.omr.sheet.Staff;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sig.SIGraph;
import org.audiveris.omr.sig.inter.AbstractNumberInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.MeasureCountInter;
import org.audiveris.omr.sig.inter.MultipleRestInter;
import org.audiveris.omr.sig.inter.NumberInter;
import org.audiveris.omr.sig.relation.MultipleRestCountRelation;
import org.audiveris.omr.ui.symbol.MusicFamily;
import org.audiveris.omr.ui.symbol.MusicFont;

import java.awt.Point;
import java.awt.Rectangle;
import java.awt.font.TextLayout;
import java.awt.geom.Rectangle2D;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;

/**
 * Class <code>MeasureCountsBuilder</code> reads the number printed above a multiple rest.
 * <p>
 * A single digit may have been classified as a number while its neighbor was discarded.
 * Check the original symbol glyphs together, before linking individual numbers.
 *
 * @author Queen405
 */
class MeasureCountsBuilder
{
    //~ Static fields/initializers -----------------------------------------------------------------

    private static final Constants constants = new Constants();

    //~ Instance fields ----------------------------------------------------------------------------

    /** The dedicated system. */
    private final SystemInfo system;

    //~ Constructors -------------------------------------------------------------------------------

    /**
     * Creates a new <code>MeasureCountsBuilder</code> object.
     *
     * @param system the dedicated system
     */
    MeasureCountsBuilder (SystemInfo system)
    {
        this.system = system;
    }

    //~ Methods ------------------------------------------------------------------------------------

    //-------------//
    // buildCounts //
    //-------------//
    /**
     * Link complete counts to the multiple rests of this system.
     */
    void buildCounts ()
    {
        final SIGraph sig = system.getSig();
        final List<Inter> rests = sig.inters(MultipleRestInter.class);
        if (rests.isEmpty()) {
            return;
        }

        final List<Glyph> symbols = system.getGroupedGlyphs(GlyphGroup.SYMBOL);
        final MusicFamily family = system.getSheet().getStub().getMusicFamily();

        for (Inter inter : rests) {
            final MultipleRestInter rest = (MultipleRestInter) inter;
            final Staff staff = rest.getStaff();
            if ((staff == null) || (rest.getMeasureCount() != null)) {
                continue;
            }

            final int interline = staff.getSpecificInterline();
            final Point center = rest.getCenter();
            final int top = staff.getFirstLine().yAt(center.x);
            final List<Glyph> digits = lookupDigits(symbols, center.x, top, interline);
            final Reading reading = readCount(digits, interline, family);

            if (reading != null) {
                final Glyph glyph = (digits.size() == 1) ? digits.get(0)
                        : system.registerGlyph(GlyphFactory.buildGlyph(digits), null);
                final Shape shape = (reading.value < 10) ? AbstractNumberInter.shapeOf(reading.value)
                        : Shape.NUMBER_CUSTOM;
                final MeasureCountInter count = new MeasureCountInter(
                        glyph,
                        shape,
                        reading.grade * Grades.intrinsicRatio);
                count.setValue(reading.value);
                count.setStaff(staff);
                sig.addVertex(count);
                sig.addEdge(rest, count, new MultipleRestCountRelation());

                // Avoid linking a constituent digit as a second count.
                for (Inter number : sig.inters(NumberInter.class)) {
                    if (glyph.getBounds().contains(number.getCenter())) {
                        number.remove();
                    }
                }
            }
        }
    }

    //~ Static Methods -----------------------------------------------------------------------------

    //--------------//
    // lookupDigits //
    //--------------//
    /**
     * Collect aligned, full-size digits centered above the rest.
     *
     * @param symbols   system symbol glyphs
     * @param x         rest abscissa
     * @param top       staff top ordinate
     * @param interline staff interline
     * @return the glyphs in reading order, or an empty list
     */
    static List<Glyph> lookupDigits (List<Glyph> symbols,
                                     int x,
                                     int top,
                                     int interline)
    {
        final List<Glyph> digits = new ArrayList<>();

        for (Glyph glyph : symbols) {
            final Rectangle box = glyph.getBounds();
            final double gap = (double) (top - box.y - box.height) / interline;

            if ((Math.abs(box.getCenterX() - x) <= interline * constants.searchRadius.getValue())
                    && (box.height >= interline * constants.minHeight.getValue())
                    && (box.height <= interline * constants.maxHeight.getValue())
                    && (box.width >= interline * constants.minWidth.getValue())
                    && (box.width <= interline * constants.maxWidth.getValue())
                    && (gap >= constants.minGap.getValue()) && (gap <= constants.maxGap.getValue())) {
                digits.add(glyph);
            }
        }

        // MusicFont lays out numbers up to 999.
        if (digits.isEmpty() || (digits.size() > 3)) {
            return List.of();
        }

        final Rectangle bounds = Glyphs.getBounds(digits);
        if (Math.abs(bounds.getCenterX() - x) > interline * constants.maxShift.getValue()) {
            return List.of();
        }

        digits.sort(Glyphs.byAbscissa);
        for (int i = 1; i < digits.size(); i++) {
            final Rectangle left = digits.get(i - 1).getBounds();
            final Rectangle right = digits.get(i).getBounds();
            final double dy = Math.abs(left.getCenterY() - right.getCenterY());
            final int dx = right.x - left.x - left.width;
            if ((dy > interline * constants.maxDy.getValue())
                    || (dx < -interline * constants.maxOverlap.getValue())
                    || (dx > interline * constants.maxDx.getValue())) {
                return List.of();
            }
        }

        return digits;
    }

    //-----------//
    // readCount //
    //-----------//
    /**
     * Read all digits, retaining the weakest grade in the sequence.
     *
     * @param digits    glyphs in reading order
     * @param interline staff interline
     * @param family    sheet music family
     * @return a reliable count or null
     */
    static Reading readCount (List<Glyph> digits,
                              int interline,
                              MusicFamily family)
    {
        int value = 0;
        double grade = 1;

        for (Glyph digit : digits) {
            final double[] scores = new double[10];

            for (MusicFamily f : EnumSet.of(
                    family, MusicFamily.Bravura, MusicFamily.Leland, MusicFamily.MusicalSymbols)) {
                final MusicFont font = MusicFont.getBaseFont(f, interline);

                for (int i = 0; i < scores.length; i++) {
                    final TextLayout layout = font.layoutNumberByCode(i);
                    if (layout != null) {
                        scores[i] = Math.max(scores[i], score(digit, layout.getOutline(null)));
                    }
                }
            }

            int best = 0;
            double second = 0;
            for (int i = 1; i < scores.length; i++) {
                if (scores[i] > scores[best]) {
                    second = scores[best];
                    best = i;
                } else {
                    second = Math.max(second, scores[i]);
                }
            }

            if (((value == 0) && (best == 0)) || (scores[best] < constants.minScore.getValue())
                    || ((scores[best] - second) < constants.minMargin.getValue())) {
                return null;
            }

            value = (10 * value) + best;
            grade = Math.min(grade, scores[best]);
        }

        return (value >= 2) ? new Reading(value, grade) : null;
    }

    //-------//
    // score //
    //-------//
    /**
     * Measure ink intersection over union after fitting the digit outline to the glyph box.
     *
     * @param glyph   the candidate digit
     * @param outline the music font digit
     * @return the fraction of matching foreground pixels
     */
    private static double score (Glyph glyph,
                                 java.awt.Shape outline)
    {
        final Rectangle2D box = outline.getBounds2D();
        final double dx = box.getWidth() / glyph.getWidth();
        final double dy = box.getHeight() / glyph.getHeight();
        int intersection = 0;
        int union = glyph.getWeight();

        for (int x = 0; x < glyph.getWidth(); x++) {
            for (int y = 0; y < glyph.getHeight(); y++) {
                if (outline.contains(
                        box.getX() + ((x + 0.5) * dx),
                        box.getY() + ((y + 0.5) * dy))) {
                    if (glyph.getRunTable().get(x, y) == 0) {
                        intersection++;
                    } else {
                        union++;
                    }
                }
            }
        }

        return (double) intersection / union;
    }

    //~ Inner Classes ------------------------------------------------------------------------------

    //-----------//
    // Constants //
    //-----------//
    private static class Constants
            extends ConstantSet
    {
        private final Scale.Fraction searchRadius = new Scale.Fraction(
                2.3,
                "Horizontal search radius for rest count digits");

        private final Scale.Fraction minHeight = new Scale.Fraction(1.4, "Minimum digit height");

        private final Scale.Fraction maxHeight = new Scale.Fraction(2.7, "Maximum digit height");

        private final Scale.Fraction minWidth = new Scale.Fraction(0.42, "Minimum digit width");

        private final Scale.Fraction maxWidth = new Scale.Fraction(2.2, "Maximum digit width");

        private final Scale.Fraction minGap = new Scale.Fraction(
                -0.2,
                "Minimum vertical gap above the staff");

        private final Scale.Fraction maxGap = new Scale.Fraction(
                1.8,
                "Maximum vertical gap above the staff");

        private final Scale.Fraction maxShift = new Scale.Fraction(
                0.6,
                "Maximum horizontal shift of count from rest center");

        private final Scale.Fraction maxDy = new Scale.Fraction(
                0.3,
                "Maximum ordinate difference between digits");

        private final Scale.Fraction maxOverlap = new Scale.Fraction(
                0.15,
                "Maximum overlap of adjacent digit boxes");

        private final Scale.Fraction maxDx = new Scale.Fraction(
                0.6,
                "Maximum horizontal gap between digits");

        private final Constant.Ratio minScore = new Constant.Ratio(
                0.72,
                "Minimum overlap with a digit template");

        private final Constant.Ratio minMargin = new Constant.Ratio(
                0.05,
                "Minimum margin over the next best digit");
    }

    //---------//
    // Reading //
    //---------//
    /** The number of measures and its recognition grade. */
    record Reading (int value,
                    double grade)
    {
    }
}
