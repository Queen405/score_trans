//------------------------------------------------------------------------------------------------//
//                                                                                                //
//                    Score Trans addition to Audiveris - created 2026-10-28.                     //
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

import java.awt.Graphics2D;
import java.awt.Rectangle;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import org.audiveris.omr.sheet.Sheet;
import org.audiveris.omr.sheet.SheetStub;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sheet.ui.SheetGradedPainter;
import org.audiveris.omr.sig.inter.AbstractNoteInter;
import org.audiveris.omr.sig.inter.AbstractTimeInter;
import org.audiveris.omr.sig.inter.ClefInter;
import org.audiveris.omr.sig.inter.Inter;
import org.audiveris.omr.sig.inter.KeyInter;
import org.audiveris.omr.sig.inter.PedalInter;
import org.audiveris.omr.sig.inter.TimePairInter;
import org.audiveris.omr.sig.inter.WedgeInter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import static org.audiveris.omr.score.ScoreTransCandidates.candidateJson;
import static org.audiveris.omr.score.ScoreTransCandidates.isClickableSemantic;
import static org.audiveris.omr.score.ScoreTransCandidates.shapeForInter;
import static org.audiveris.omr.score.ScoreTransCandidates.xmlRole;
import static org.audiveris.omr.score.ScoreTransGlyphs.appendSuspiciousGlyphs;
import static org.audiveris.omr.score.ScoreTransHitGeometry.appendMeasureLocator;
import static org.audiveris.omr.score.ScoreTransHitGeometry.escape;
import static org.audiveris.omr.score.ScoreTransHitGeometry.hitArea;
import static org.audiveris.omr.score.ScoreTransHitGeometry.svgPath;

/** 输出透明叠加图和版本 3 来源映射，坐标与原始谱页保持一致。 */
public final class ScoreTransOverlayExporter
{
    private static final Logger logger = LoggerFactory.getLogger(
            ScoreTransOverlayExporter.class);

    private ScoreTransOverlayExporter ()
    {
    }

    /** Emit an intermediate paint layer without building the final source-map candidates. */
    public static void exportProgress (Sheet sheet, int sheetNumber, String stage, Path outputDir)
    {
        try {
            final String name = "live-overlay-" + stage + "-" + sheetNumber + ".png";
            final Path tmp = Files.createTempFile(outputDir, ".live-overlay-", ".png");
            try {
                writeOverlay(sheet, tmp);
                Files.move(tmp, outputDir.resolve(name), StandardCopyOption.ATOMIC_MOVE,
                           StandardCopyOption.REPLACE_EXISTING);
                System.out.println("SCORE_TRANS_OVERLAY " + stage + " " + name);
                System.out.flush();
            } finally {
                Files.deleteIfExists(tmp);
            }
        } catch (Exception ex) {
            logger.warn("Score Trans live overlay failed at {}: {}", stage, ex.toString());
        }
    }

    /**
     * Export one transparent PNG per sheet and a versioned sidecar.
     *
     * @param stubs      selected valid sheets
     * @param outputDir Audiveris output directory
     * @throws IOException if an output cannot be written
     */
    public static void export (List<SheetStub> stubs,
                               Path outputDir)
        throws IOException
    {
        Files.createDirectories(outputDir);
        final StringBuilder json = new StringBuilder();
        json.append("{\"version\":3,\"sheets\":[");
        boolean firstSheet = true;

        for (SheetStub stub : stubs) {
            final Sheet sheet = stub.getSheet();
            if (sheet == null || sheet.getWidth() <= 0 || sheet.getHeight() <= 0) {
                continue;
            }

            final String overlayName = "overlay_sheet" + stub.getNumber() + ".png";
            writeOverlay(sheet, outputDir.resolve(overlayName));

            if (!firstSheet) {
                json.append(',');
            }
            firstSheet = false;
            appendSheet(json, sheet, stub.getNumber(), overlayName);
        }
        json.append("]}");
        Files.writeString(
                outputDir.resolve("score-link-map.json"),
                json.toString(),
                StandardCharsets.UTF_8);
        logger.info("Score Trans overlay sidecar exported to {}", outputDir);
    }

    private static void writeOverlay (Sheet sheet,
                                      Path path)
        throws IOException
    {
        final BufferedImage image = new BufferedImage(
                sheet.getWidth(),
                sheet.getHeight(),
                BufferedImage.TYPE_INT_ARGB);
        final Graphics2D g = image.createGraphics();
        try {
            g.setClip(0, 0, image.getWidth(), image.getHeight());
            g.setRenderingHint(
                    RenderingHints.KEY_ANTIALIASING,
                    RenderingHints.VALUE_ANTIALIAS_ON);
            g.setRenderingHint(
                    RenderingHints.KEY_TEXT_ANTIALIASING,
                    RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
            new SheetGradedPainter(sheet, g, false, false, true).process();
        } finally {
            g.dispose();
        }
        ImageIO.write(image, "png", path.toFile());
    }

    private static void appendSheet (StringBuilder json,
                                     Sheet sheet,
                                     int sheetIndex,
                                     String overlayName)
    {
        json.append("{\"sheet_index\":")
                .append(sheetIndex)
                .append(",\"width\":")
                .append(sheet.getWidth())
                .append(",\"height\":")
                .append(sheet.getHeight())
                .append(",\"overlay_file\":\"")
                .append(overlayName)
                .append("\",\"elements\":[");

        final List<Inter> elements = new ArrayList<>();
        final Set<String> exportedSourceIds = new HashSet<>();
        for (SystemInfo system : sheet.getSystems()) {
            for (Inter inter : system.getSig().vertexSet()) {
                if (inter.isRemoved()) {
                    continue;
                }
                if (inter instanceof AbstractNoteInter note) {
                    exportedSourceIds.addAll(ScoreTransProvenance.sourceIds(note));
                } else if (inter instanceof ClefInter
                        || inter instanceof KeyInter
                        || inter instanceof AbstractTimeInter
                        || inter instanceof TimePairInter
                        || inter instanceof WedgeInter
                        || inter instanceof PedalInter) {
                    final String id = ScoreTransProvenance.sourceId(inter);
                    if (id != null) {
                        exportedSourceIds.add(id);
                    }
                }
            }
        }

        for (SystemInfo system : sheet.getSystems()) {
            for (Inter inter : system.getSig().vertexSet()) {
                if (!inter.isRemoved()
                        && isClickableSemantic(inter)
                        && exportedSourceIds.contains(ScoreTransProvenance.sourceId(inter))) {
                    elements.add(inter);
                }
            }
        }
        elements.sort(Comparator.comparingInt(Inter::getId));

        boolean first = true;
        for (Inter inter : elements) {
            final Rectangle bounds = inter.getBounds();
            if (bounds == null || bounds.isEmpty()) {
                continue;
            }
            if (!first) {
                json.append(',');
            }
            first = false;
            appendElement(json, inter, bounds, sheet);
        }
        appendSuspiciousGlyphs(json, sheet);
        json.append("}");
    }

    private static void appendElement (StringBuilder json,
                                       Inter inter,
                                       Rectangle bounds,
                                       Sheet sheet)
    {
        final String sourceId = ScoreTransProvenance.sourceId(inter);
        json.append("{\"source_id\":\"")
                .append(sourceId)
                .append("\",\"inter_id\":")
                .append(inter.getId())
                .append(",\"shape\":\"")
                .append(escape(shapeForInter(inter)))
                .append("\",\"grade\":")
                .append(String.format(java.util.Locale.ROOT, "%.6f", inter.getBestGrade()))
                .append(",\"candidates\":")
                .append(candidateJson(inter, sheet))
                .append(",\"bounds\":{\"x\":")
                .append(bounds.x)
                .append(",\"y\":")
                .append(bounds.y)
                .append(",\"width\":")
                .append(bounds.width)
                .append(",\"height\":")
                .append(bounds.height)
                .append("},\"hit_path\":\"")
                .append(escape(svgPath(hitArea(inter, bounds))))
                .append("\",\"musicxml_locator\":{\"attribute\":\"id\",\"contains\":\"")
                .append(xmlRole(inter))
                .append("-")
                .append(sourceId.replace(':', '-'))
                .append("\"}");
        appendMeasureLocator(json, sheet, bounds);
        json.append('}');
    }
}
