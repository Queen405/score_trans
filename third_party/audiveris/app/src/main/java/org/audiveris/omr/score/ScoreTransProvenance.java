//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                    Score Trans addition to Audiveris - created 2026-10-24.                     //
//                                                                                                //
//------------------------------------------------------------------------------------------------//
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

package org.audiveris.omr.score;

import org.audiveris.omr.sig.SIGraph;
import org.audiveris.omr.sig.inter.AbstractChordInter;
import org.audiveris.omr.sig.inter.AbstractNoteInter;
import org.audiveris.omr.sig.inter.AbstractPauseInter;
import org.audiveris.omr.sig.inter.AlterInter;
import org.audiveris.omr.sig.inter.ArpeggiatoInter;
import org.audiveris.omr.sig.inter.ArticulationInter;
import org.audiveris.omr.sig.inter.AugmentationDotInter;
import org.audiveris.omr.sig.inter.BowInter;
import org.audiveris.omr.sig.inter.DynamicsInter;
import org.audiveris.omr.sig.inter.FermataInter;
import org.audiveris.omr.sig.inter.FingeringInter;
import org.audiveris.omr.sig.inter.HeadInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.OrnamentInter;
import org.audiveris.omr.sig.inter.PluckingInter;
import org.audiveris.omr.sig.inter.SlurInter;
import org.audiveris.omr.sig.inter.TupletInter;
import org.audiveris.omr.sig.relation.ChordArpeggiatoRelation;
import org.audiveris.omr.sig.relation.ChordArticulationRelation;
import org.audiveris.omr.sig.relation.ChordBowRelation;
import org.audiveris.omr.sig.relation.ChordDynamicsRelation;
import org.audiveris.omr.sig.relation.ChordOrnamentRelation;
import org.audiveris.omr.sig.relation.ChordPauseRelation;
import org.audiveris.omr.sig.relation.FermataChordRelation;
import org.audiveris.omr.sig.relation.Relation;
import org.audiveris.omr.sig.relation.SlurHeadRelation;
import org.audiveris.omr.util.HorizontalSide;

import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;

/**
 * Utilities shared by Score Trans' MusicXML provenance and overlay sidecar exporters.
 */
public final class ScoreTransProvenance
{
    private ScoreTransProvenance ()
    {
    }

    /**
     * Build an application-level source key.
     *
     * @param inter source interpretation
     * @return source key, for example {@code s1:i42}, or null for synthetic elements
     */
    public static String sourceId (Inter inter)
    {
        final SIGraph sig = inter.getSig();
        if (sig == null || inter.getId() <= 0) {
            return null;
        }
        final int sheet = sig.getSystem().getSheet().getStub().getNumber();
        return "s" + sheet + ":i" + inter.getId();
    }

    public static String xmlId (String role,
                                Inter inter)
    {
        final String id = sourceId(inter);
        return id == null ? null : role + "-" + id.replace(':', '-');
    }

    /**
     * Build the schema-valid MusicXML note ID carrying every exact Audiveris source used for the
     * note. A role can occur more than once; a numeric suffix keeps every field unique.
     *
     * @param note source note or rest
     * @return MusicXML XML-ID, or null when there is no source to map
     */
    public static String noteXmlId (AbstractNoteInter note)
    {
        final LinkedHashMap<String, Inter> sources = collectSources(note);
        if (sources.isEmpty()) {
            return null;
        }
        final StringBuilder id = new StringBuilder("st");
        for (Map.Entry<String, Inter> entry : sources.entrySet()) {
            id.append("__")
                    .append(xmlId(entry.getKey(), entry.getValue()));
        }
        return id.toString();
    }

    /**
     * Report every source ID that is provably represented by this MusicXML note.
     *
     * @param note source note or rest
     * @return exact application source IDs
     */
    public static Set<String> sourceIds (AbstractNoteInter note)
    {
        final Set<String> ids = new LinkedHashSet<>();
        for (Inter source : collectSources(note).values()) {
            ids.add(sourceId(source));
        }
        return ids;
    }

    private static LinkedHashMap<String, Inter> collectSources (AbstractNoteInter note)
    {
        final LinkedHashMap<String, Inter> sources = new LinkedHashMap<>();
        final SIGraph sig = note.getSig();
        if (sig == null) {
            return sources;
        }
        put(sources, "n", note);

        if (note instanceof HeadInter head) {
            final AlterInter accidental = head.getAccidental();
            if (accidental != null) {
                put(sources, "a", accidental);
            }
            final FingeringInter fingering = head.getFingering();
            if (fingering != null) {
                put(sources, "fi", fingering);
            }
            final PluckingInter plucking = head.getPlucking();
            if (plucking != null) {
                put(sources, "pl", plucking);
            }
        }

        final AugmentationDotInter firstDot = note.getFirstAugmentationDot();
        if (firstDot != null) {
            put(sources, "ad", firstDot);
            final AugmentationDotInter secondDot = firstDot.getSecondAugmentationDot();
            if (secondDot != null) {
                put(sources, "ad", secondDot);
            }
        }

        final AbstractChordInter chord = note.getChord();
        // A loose note/rest may not belong to any chord yet. It still has its
        // own source id (and possibly slur relations), so keep exporting it
        // instead of failing the whole sidecar with a NullPointerException.
        final boolean firstInChord = chord != null && chord.getNotes().indexOf(note) == 0;

        if (firstInChord) {
            for (Relation relation : sig.edgesOf(chord)) {
                final Inter other = sig.getOppositeInter(chord, relation);
                if (relation instanceof ChordArticulationRelation
                        && other instanceof ArticulationInter) {
                    put(sources, "ar", other);
                } else if (relation instanceof ChordOrnamentRelation
                        && other instanceof OrnamentInter) {
                    put(sources, "or", other);
                } else if (relation instanceof ChordDynamicsRelation
                        && other instanceof DynamicsInter) {
                    put(sources, "dy", other);
                } else if (relation instanceof ChordBowRelation && other instanceof BowInter) {
                    put(sources, "bo", other);
                } else if (relation instanceof ChordPauseRelation
                        && other instanceof AbstractPauseInter) {
                    put(sources, "pa", other);
                } else if (relation instanceof ChordArpeggiatoRelation
                        && other instanceof ArpeggiatoInter) {
                    put(sources, "ap", other);
                } else if (relation instanceof FermataChordRelation
                        && other instanceof FermataInter) {
                    put(sources, "fe", other);
                }
            }

            final TupletInter tuplet = chord.getTuplet();
            if (tuplet != null) {
                put(sources, "tu", tuplet);
            }
        }

        for (Relation relation : sig.getRelations(note, SlurHeadRelation.class)) {
            final SlurInter slur = (SlurInter) sig.getOppositeInter(note, relation);
            final String prefix = slur.isTie() ? "t" : "s";
            final String role = prefix
                    + ((slur.getHead(HorizontalSide.LEFT) == note) ? "s" : "e");
            put(sources, role, slur);
        }

        return sources;
    }

    private static void put (LinkedHashMap<String, Inter> sources,
                             String role,
                             Inter inter)
    {
        if (sourceId(inter) == null) {
            return;
        }
        String key = role;
        int suffix = 2;
        while (sources.containsKey(key)) {
            key = role + suffix++;
        }
        sources.put(key, inter);
    }
}
