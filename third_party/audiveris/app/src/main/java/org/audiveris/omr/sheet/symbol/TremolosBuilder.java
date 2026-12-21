//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                 T r e m o l o s B u i l d e r                                  //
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
import org.audiveris.omr.glyph.Grades;
import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.run.Orientation;
import org.audiveris.omr.run.RunTable;
import org.audiveris.omr.sheet.Picture;
import org.audiveris.omr.sheet.Scale;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sig.SIGraph;
import org.audiveris.omr.sig.inter.HeadChordInter;
import org.audiveris.omr.sig.inter.HeadInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.StemInter;
import org.audiveris.omr.sig.inter.TremoloInter;
import org.audiveris.omr.sig.relation.ChordOrnamentRelation;
import org.audiveris.omr.sig.relation.Relation;

import ij.process.ByteProcessor;

import java.awt.Point;
import java.awt.Rectangle;
import java.util.ArrayList;
import java.util.List;

/**
 * Class <code>TremolosBuilder</code> checks the original strokes of a tremolo.
 * <p>
 * Erasing a stem before symbol recognition splits each stroke in two. The classifier
 * can then miss the tremolo or retain only part of it. Look for parallel strokes on
 * both sides of the stem, or next to the outer heads of a whole chord.
 */
class TremolosBuilder
{
    //~ Static fields/initializers -----------------------------------------------------------------

    private static final Constants constants = new Constants();

    //~ Instance fields ----------------------------------------------------------------------------

    private final SIGraph sig;

    private final ByteProcessor image;

    //~ Constructors -------------------------------------------------------------------------------

    /**
     * Creates a new <code>TremolosBuilder</code> object.
     *
     * @param system the system to process
     */
    TremolosBuilder (SystemInfo system)
    {
        sig = system.getSig();
        image = system.getSheet().getPicture().getSource(Picture.SourceKey.NO_STAFF);
    }

    //~ Methods ------------------------------------------------------------------------------------

    //---------------//
    // buildTremolos //
    //---------------//
    /**
     * Check the stems and whole chords of the system.
     */
    void buildTremolos ()
    {
        for (Inter inter : sig.inters(StemInter.class)) {
            final StemInter stem = (StemInter) inter;
            final List<HeadChordInter> chords = stem.getChords();

            if ((chords.size() != 1) || (stem.getStaff() == null)) {
                continue;
            }

            final int interline = stem.getStaff().getSpecificInterline();
            final Rectangle box = stem.getBounds();
            final Pattern pattern = lookup(
                    image,
                    stem.getCenter().x,
                    box.y,
                    box.y + box.height - 1,
                    interline,
                    !stem.getBeams().isEmpty());

            if ((pattern != null) && stem.getHeads().stream()
                    .anyMatch(h -> !pattern.bounds.contains(h.getCenter())
                            && (h.isGood() || stem.isGood()))) {
                link(pattern, stem, chords.get(0));
            }
        }

        for (Inter inter : sig.inters(Shape.WHOLE_NOTE)) {
            final HeadInter head = (HeadInter) inter;
            final HeadChordInter chord = head.getChord();

            if ((chord == null) || (head.getStaff() == null)) {
                continue;
            }

            final Point center = head.getCenter();
            final int il = head.getStaff().getSpecificInterline();

            for (int dir : new int[] { -1, 1 }) {
                // Seconds may have displaced heads. Only an aligned head can
                // hide the stroke in the current column.
                if (chord.getNotes().stream()
                        .map(Inter::getCenter)
                        .anyMatch(p -> (dir * (p.y - center.y) > 0)
                                && (Math.abs(p.x - center.x) < il))) {
                    continue;
                }

                final int near = center.y + dir * il;
                final int far = center.y + dir * 4 * il;
                final Pattern pattern = lookup(
                        image,
                        center.x,
                        Math.min(near, far),
                        Math.max(near, far),
                        il,
                        false);

                if (pattern != null) {
                    link(pattern, head, chord);
                }
            }
        }
    }

    //------//
    // link //
    //------//
    /**
     * Replace partial interpretations only after validating the new attachment.
     *
     * @param pattern the measured strokes
     * @param anchor  the related stem or whole head
     * @param chord   the related chord
     */
    private void link (Pattern pattern,
                       Inter anchor,
                       HeadChordInter chord)
    {
        final List<TremoloInter> fragments = new ArrayList<>();

        for (Relation rel : sig.getRelations(chord, ChordOrnamentRelation.class)) {
            if (sig.getOppositeInter(chord, rel) instanceof TremoloInter tremolo) {
                if (rel.isManual() || tremolo.isManual() || tremolo.isFrozen()
                        || !tremolo.getBounds().intersects(pattern.bounds)
                        || (tremolo.getTremoloValue() >= pattern.count)) {
                    return;
                }

                fragments.add(tremolo);
            }
        }

        final TremoloInter tremolo = TremoloInter.createValidAdded(
                pattern.strokeGlyph(image, anchor instanceof StemInter stem ? stem : null),
                pattern.count,
                pattern.grade,
                anchor);

        if (tremolo != null) {
            fragments.forEach(Inter::remove);

            // A gap between strokes can also have produced a weak hollow head.
            if (anchor instanceof StemInter stem) {
                for (HeadInter head : stem.getHeads()) {
                    if ((head.getShape() == Shape.NOTEHEAD_VOID) && !head.isManual()
                            && !head.isFrozen() && (head.getGrade() < Grades.ratherGoodHeadGrade)
                            && (head.getStems().size() == 1)
                            && pattern.bounds.contains(head.getCenter())) {
                        head.remove();
                    }
                }
            }
        }
    }

    //~ Static Methods -----------------------------------------------------------------------------

    //--------//
    // lookup //
    //--------//
    /**
     * Locate the longest group with clear gaps and visible ends on each stroke.
     *
     * @param image     staff-free image, with stems still present
     * @param x         anchor abscissa
     * @param top       first possible stroke center
     * @param bottom    last possible stroke center
     * @param interline local staff interline
     * @param beamed    true if the stem is attached to a beam
     * @return the best matching pattern or null
     */
    static Pattern lookup (ByteProcessor image,
                           int x,
                           int top,
                           int bottom,
                           int interline,
                           boolean beamed)
    {
        if ((interline < 10) || (x < interline) || (x + interline >= image.getWidth())) {
            return null;
        }

        final int pitch = Scale.InterlineScale.toPixels(interline, constants.spacing);
        final int start = Math.max(interline, top);
        final int stop = Math.min(bottom, image.getHeight() - interline - 1);
        final int dy = interline / 8;
        final int dx = interline / 2;

        for (int n = 3; n >= 1; n--) {
            final int span = (n - 1) * pitch;
            double best = 0;
            int bestY = 0;

            for (int y = start; y <= stop - span; y++) {
                if ((image.get(x - dx, y + dy) != 0) || (image.get(x + dx, y - dy) != 0)) {
                    continue;
                }

                final double score = evaluate(image, x, y, interline, pitch, n);

                if (score > best) {
                    // An attached beam already gives us the stem end. Elsewhere require
                    // the diagonal contrast of a stroke to rule out rectangular rests.
                    if ((n == 1) && !beamed && !hasInclination(image, x, y, interline)) {
                        continue;
                    }

                    best = score;
                    bestY = y;
                }
            }

            if (best > 0) {
                final int width = Scale.InterlineScale.toPixels(interline, constants.width);
                final int height = Scale.InterlineScale.toPixels(interline, constants.height);
                final Rectangle bounds = new Rectangle(
                        x - width / 2,
                        bestY - height / 2,
                        width,
                        span + height);

                return new Pattern(bounds, n, Grades.intrinsicRatio * best, bestY, pitch);
            }
        }

        return null;
    }

    //----------//
    // evaluate //
    //----------//
    /**
     * Sample the ink and the adjacent white space along the slope of each stroke.
     * Leave the central strip out of the test because it may contain the stem.
     *
     * @param image     staff-free image
     * @param x         anchor abscissa
     * @param y         ordinate of the first stroke
     * @param interline local staff interline
     * @param pitch     spacing between stroke centers
     * @param count     number of strokes
     * @return proportion of matching samples or zero if a check failed
     */
    private static double evaluate (ByteProcessor image,
                                    int x,
                                    int y,
                                    int interline,
                                    int pitch,
                                    int count)
    {
        final double slope = constants.slope.getValue();
        final int inset = (int) Math.rint(0.14 * interline);
        final int gap = (int) Math.rint(0.37 * interline);
        final int outside = (int) Math.rint(0.85 * interline);
        int ink = 0;
        int white = 0;
        int ends = 0;

        for (int i = 0; i < count; i++) {
            final int center = y + i * pitch;
            int clear = 0;

            for (int side = -1; side <= 1; side += 2) {
                // Four columns on either side, from 0.2 to 0.5 interline.
                for (int j = 2; j <= 5; j++) {
                    final int dx = side * (int) Math.rint(0.1 * j * interline);
                    final int row = center + (int) Math.rint(slope * dx);

                    for (int k = -1; k <= 1; k++) {
                        if (image.get(x + dx, row + k * inset) == 0) {
                            ink++;
                        }
                    }

                    if (image.get(x + dx, row - gap) != 0) {
                        white++;
                    }

                    if (image.get(x + dx, row + gap) != 0) {
                        white++;
                    }
                }

                final int dx = side * outside;
                final int row = center + (int) Math.rint(slope * dx);

                for (int k = -1; k <= 1; k++) {
                    if (image.get(x + dx, row + k * inset) != 0) {
                        clear++;
                    }
                }
            }

            // A beam extends beyond the expected stroke ends.
            if (clear < 3) {
                return 0;
            }

            ends += clear;
        }

        final double score = (ink + white + ends) / (46.0 * count);

        if ((ink < 24 * count * constants.minInk.getValue())
                || (white < 16 * count * constants.minWhite.getValue())
                || (ends < 6 * count * constants.minWhite.getValue())
                || ((count == 1) && (score < constants.minSingleScore.getValue()))) {
            return 0;
        }

        return score;
    }

    //----------------//
    // hasInclination //
    //----------------//
    /**
     * Compare opposite corners of a single stroke. An isolated horizontal rest
     * can fit the core of the template, but has no diagonal contrast.
     *
     * @param image     staff-free image
     * @param x         stroke center abscissa
     * @param y         stroke center ordinate
     * @param interline local staff interline
     * @return true if the lower left and upper right corners carry more ink
     */
    private static boolean hasInclination (ByteProcessor image,
                                           int x,
                                           int y,
                                           int interline)
    {
        int contrast = 0;

        for (int i = 3; i <= 5; i++) {
            final int dx = (int) Math.rint(0.1 * i * interline);

            for (int j = 2; j <= 4; j++) {
                final int dy = (int) Math.rint(0.1 * j * interline);
                contrast += image.get(x - dx, y - dy) + image.get(x + dx, y + dy);
                contrast -= image.get(x - dx, y + dy) + image.get(x + dx, y - dy);
            }
        }

        return contrast >= (18 * 255 * constants.minSingleContrast.getValue());
    }

    //~ Inner Classes ------------------------------------------------------------------------------

    //-----------//
    // Constants //
    //-----------//
    private static class Constants
            extends ConstantSet
    {
        private final Scale.Fraction spacing = new Scale.Fraction(
                0.75,
                "Vertical distance between successive tremolo strokes");

        private final Scale.Fraction width = new Scale.Fraction(1.3, "Width of a tremolo stroke");

        private final Scale.Fraction height = new Scale.Fraction(
                0.85,
                "Height of the bounding box of a tremolo stroke");

        private final Constant.Double slope = new Constant.Double(
                "tangent",
                -0.25,
                "Slope of a tremolo stroke");

        private final Constant.Ratio minInk = new Constant.Ratio(0.91, "Minimum ink coverage");

        private final Constant.Ratio minWhite = new Constant.Ratio(0.72, "Minimum clear space");

        private final Constant.Ratio minSingleScore = new Constant.Ratio(
                0.95,
                "Minimum score for an isolated tremolo stroke");

        private final Constant.Ratio minSingleContrast = new Constant.Ratio(
                0.5,
                "Minimum diagonal contrast for an isolated tremolo stroke");
    }

    //---------//
    // Pattern //
    //---------//
    /** A group of parallel strokes measured in the staff-free image. */
    record Pattern (Rectangle bounds,
                    int count,
                    double grade,
                    int firstY,
                    int pitch)
    {
        /** Follow each measured stroke without picking up the stem or adjacent symbols. */
        Glyph strokeGlyph (ByteProcessor image, StemInter stem)
        {
            // The anchor can be slightly off center. Follow connected ink up to the
            // outer sample columns used by evaluate().
            final int margin = pitch / 4;
            final int left = bounds.x - extension(image, bounds.x, -1, margin);
            final int right = bounds.x + bounds.width - 1;
            final int width = right + extension(image, right, 1, margin) - left + 1;
            final RunTable runs = new RunTable(Orientation.VERTICAL, width, bounds.height);
            final int radius = (pitch - 1) / 2;
            for (int col = 0; col < width; col++) {
                final int x = left + col;
                for (int i = 0; i < count; i++) {
                    final int y = strokeY(x, i);
                    if (!strokePixel(image, stem, x, y)) {
                        continue;
                    }
                    int top = y;
                    int bottom = y;
                    while (top > Math.max(bounds.y, y - radius)
                            && strokePixel(image, stem, x, top - 1)) {
                        top--;
                    }
                    while (bottom < Math.min(bounds.y + bounds.height - 1, y + radius)
                            && strokePixel(image, stem, x, bottom + 1)) {
                        bottom++;
                    }
                    runs.addRun(col, top - bounds.y, bottom - top + 1);
                }
            }
            return new Glyph(left, bounds.y, runs);
        }

        private static boolean strokePixel (ByteProcessor image, StemInter stem, int x, int y)
        {
            return image.get(x, y) == 0 && (stem == null || !stem.contains(new Point(x, y)));
        }

        private int strokeY (int x, int index)
        {
            final int dx = x - (bounds.x + bounds.width / 2);
            return firstY + index * pitch + (int) Math.rint(constants.slope.getValue() * dx);
        }

        private int extension (ByteProcessor image, int edge, int direction, int limit)
        {
            for (int step = 0; step <= limit; step++) {
                final int x = edge + step * direction;
                for (int i = 0; i < count; i++) {
                    if (image.get(x, strokeY(x, i)) != 0) {
                        return Math.max(0, step - 1);
                    }
                }
            }
            return limit;
        }
    }
}
