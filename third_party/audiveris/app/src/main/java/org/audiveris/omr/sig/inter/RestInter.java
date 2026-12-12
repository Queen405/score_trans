//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                                        R e s t I n t e r                                       //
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

package org.audiveris.omr.sig.inter;

import org.audiveris.omr.constant.Constant;
import org.audiveris.omr.constant.ConstantSet;
import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.glyph.Shape;
import org.audiveris.omr.math.GeoUtil;
import org.audiveris.omr.sheet.Scale;
import org.audiveris.omr.sheet.Staff;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sheet.rhythm.Measure;
import org.audiveris.omr.sig.relation.Containment;
import org.audiveris.omr.sig.relation.Link;
import org.audiveris.omr.sig.relation.TremoloWholeRelation;
import org.audiveris.omr.sig.ui.AdditionTask;
import org.audiveris.omr.sig.ui.UITask;
import org.audiveris.omr.util.HorizontalSide;
import org.audiveris.omr.util.WrappedBoolean;
import org.audiveris.omr.util.Wrapper;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.awt.Point;
import java.awt.Rectangle;
import java.awt.geom.Point2D;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import javax.xml.bind.annotation.XmlRootElement;

/**
 * Class <code>RestInter</code> represents a rest note.
 *
 * @author Hervé Bitteur
 */
@XmlRootElement(name = "rest")
public class RestInter
        extends AbstractNoteInter
{
    //~ Static fields/initializers -----------------------------------------------------------------

    private static final Constants constants = new Constants();

    private static final Logger logger = LoggerFactory.getLogger(RestInter.class);

    //~ Constructors -------------------------------------------------------------------------------

    /**
     * No-argument constructor meant for JAXB (and dummy measure).
     */
    protected RestInter ()
    {
    }

    /**
     * Creates a new RestInter object.
     *
     * @param glyph underlying glyph
     * @param shape rest shape
     * @param grade evaluation value
     * @param staff the related staff
     * @param pitch the rest pitch
     */
    public RestInter (Glyph glyph,
                      Shape shape,
                      Double grade,
                      Staff staff,
                      Double pitch)
    {
        super(glyph, null, shape, grade, staff, pitch);
    }

    //~ Methods ------------------------------------------------------------------------------------

    //--------//
    // accept //
    //--------//
    @Override
    public void accept (InterVisitor visitor)
    {
        visitor.visit(this);
    }

    //----------//
    // getChord //
    //----------//
    /**
     * Report the containing rest chord.
     *
     * @return containing rest chord
     */
    @Override
    public RestChordInter getChord ()
    {
        return (RestChordInter) getEnsemble();
    }

    //--------//
    // preAdd //
    //--------//
    @Override
    public List<? extends UITask> preAdd (WrappedBoolean cancel,
                                          Wrapper<Inter> toPublish)
    {
        // Standard addition task for this rest
        final List<UITask> tasks = new ArrayList<>(super.preAdd(cancel, toPublish));

        // Wrap this rest within a rest chord
        final RestChordInter restChord = new RestChordInter(null);
        restChord.setManual(true);
        restChord.setStaff(staff);

        tasks.add(
                new AdditionTask(
                        staff.getSystem().getSig(),
                        restChord,
                        getBounds(),
                        Arrays.asList(new Link(this, new Containment(), true))));

        return tasks;
    }

    //~ Static Methods -----------------------------------------------------------------------------

    //-------------//
    // createValid //
    //-------------//
    /**
     * Try to create a Rest inter.
     * <p>
     * A rest cannot overlap a head-chord at the same abscissa. A rectangular rest
     * above or below a whole chord must also be distinguished from a tremolo stroke.
     *
     * @param glyph            underlying glyph
     * @param shape            precise shape
     * @param grade            evaluation value
     * @param system           the related system
     * @param systemHeadChords abscissa-ordered list of head-chords in this system
     * @return the created instance or null if failed
     */
    public static RestInter createValid (Glyph glyph,
                                         Shape shape,
                                         double grade,
                                         SystemInfo system,
                                         List<Inter> systemHeadChords)
    {
        final Point centroid = glyph.getCentroid();

        // Pick up the closest staff
        final Staff restStaff = system.getClosestStaff(centroid);

        if ((restStaff == null) || restStaff.isTablature()) {
            return null;
        }

        final Measure measure = restStaff.getPart().getMeasureAt(centroid);

        if (measure == null) {
            return null;
        }

        // Check horizontal position WRT head-chords
        final Scale scale = system.getSheet().getScale();
        final int minDx = scale.toPixels(constants.minInterChordDx);
        final Rectangle glyphBox = glyph.getBounds();
        final Point2D restCenter = GeoUtil.center2D(glyphBox);
        final Rectangle fatBox = new Rectangle(glyphBox);
        fatBox.grow(minDx, 0);

        // All head-chords in staff measure
        final int left = measure.getAbscissa(HorizontalSide.LEFT, restStaff);
        final int right = measure.getAbscissa(HorizontalSide.RIGHT, restStaff);
        final List<Inter> measureChords = Inters.inters(systemHeadChords, (Inter inter) -> {
            if (inter.getStaff() != restStaff) {
                return false;
            }

            final Point center = inter.getCenter();

            return (center.x > left) && (center.x <= right); // Away from left, include right
        });

        for (Inter chord : measureChords) {
            // Removing a stem can leave half of a double tremolo looking like a breve rest.
            if ((shape == Shape.BREVE_REST) && (chord instanceof HeadChordInter headChord)) {
                final StemInter stem = headChord.getStem();

                if ((stem != null) && touchesStem(glyphBox, stem.getBounds(), scale.getMaxStem())) {
                    return null;
                }
            }

            final double dx = Math.abs(chord.getCenter2D().getX() - restCenter.getX());

            if (dx >= minDx) {
                continue;
            }

            if (fatBox.intersects(chord.getBounds())) {
                if (glyph.isVip() || logger.isDebugEnabled()) {
                    logger.info("Discarded stuck rest candidate glyph#{}", glyph.getId());
                }

                return null;
            }

            if (((shape == Shape.HALF_REST) || (shape == Shape.WHOLE_REST))
                    && (chord instanceof HeadChordInter headChord) && headChord.isWholeHead()
                    && isTremoloStroke(
                            glyph,
                            chord.getBounds(),
                            scale,
                            system.getSheet().getSkew().getSlope(),
                            system.getProfile())) {
                return null;
            }
        }

        // Pitch value WRT staff
        final double restPitch = restStaff.pitchPositionOf(centroid);

        RestInter restInter = new RestInter(glyph, shape, grade, restStaff, restPitch);
        restStaff.addNote(restInter);

        return restInter;
    }

    //-----------------//
    // isTremoloStroke //
    //-----------------//
    /**
     * Check for an oblique stroke aligned with a whole chord.
     * The outer stroke of a multiple tremolo may lie farther from the chord than
     * the stroke directly linked to the head.
     *
     * @param glyph    candidate rest
     * @param chordBox bounds of the whole chord
     * @param scale    sheet scale
     * @param skew     sheet slope
     * @param profile  system profile
     * @return true for a likely tremolo stroke
     */
    static boolean isTremoloStroke (Glyph glyph,
                                    Rectangle chordBox,
                                    Scale scale,
                                    double skew,
                                    int profile)
    {
        final Rectangle box = glyph.getBounds();
        final double dx = Math.abs(box.getCenterX() - chordBox.getCenterX());

        return (dx <= scale.toPixels(TremoloWholeRelation.getCenterDxMaximum(profile)))
                && (GeoUtil.yGap(box, chordBox) <= scale.toPixels(constants.maxTremoloGap))
                && TremoloInter.isTremoloWidth(box.width, scale)
                && ((glyph.getSlope() - skew) < constants.minRestSlope.getValue());
    }

    //-------------//
    // touchesStem //
    //-------------//
    /**
     * Check whether a stem runs alongside the full height of a rest candidate.
     *
     * @param rest   bounds of the candidate
     * @param stem   bounds of the stem
     * @param margin horizontal allowance for stem removal
     * @return true if the candidate could be a fragment attached to this stem
     */
    static boolean touchesStem (Rectangle rest,
                                Rectangle stem,
                                int margin)
    {
        return (stem.y <= rest.y) && (stem.getMaxY() >= rest.getMaxY())
                && (GeoUtil.xGap(stem, rest) <= margin);
    }

    //~ Inner Classes ------------------------------------------------------------------------------

    //-----------//
    // Constants //
    //-----------//
    private static class Constants
            extends ConstantSet
    {
        private final Constant.Double suspiciousPitchPosition = new Constant.Double(
                "PitchPosition",
                2.0,
                "Maximum absolute pitch position for a rest to avoid additional checks");

        private final Scale.Fraction minInterChordDx = new Scale.Fraction(
                0.5,
                "Minimum horizontal delta between two chords");

        private final Scale.Fraction maxTremoloGap = new Scale.Fraction(
                2.5,
                "Maximum vertical gap from a whole chord to the outermost tremolo stroke");

        private final Constant.Double minRestSlope = new Constant.Double(
                "tangent",
                -0.15,
                "Minimum slope of a rectangular rest aligned with a whole chord");
    }
}
