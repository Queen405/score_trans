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

import java.awt.Point;
import java.awt.Rectangle;
import java.awt.geom.Area;
import java.awt.geom.PathIterator;
import java.awt.geom.Point2D;
import org.audiveris.omr.glyph.Glyph;
import org.audiveris.omr.sheet.Sheet;
import org.audiveris.omr.sheet.Staff;
import org.audiveris.omr.sheet.SystemInfo;
import org.audiveris.omr.sheet.rhythm.Measure;
import org.audiveris.omr.sheet.rhythm.MeasureStack;
import org.audiveris.omr.sig.inter.Inter;

/** 原谱命中轮廓及对应小节。透明区域不扩大到整块包围盒。 */
final class ScoreTransHitGeometry
{
    private ScoreTransHitGeometry ()
    {
    }

    /** Attach the exact MusicXML measure that contains a source location. */
    static void appendMeasureLocator (StringBuilder json,
                                              Sheet sheet,
                                              Rectangle bounds)
    {
        final Point2D center = new Point2D.Double(bounds.getCenterX(), bounds.getCenterY());
        Staff closestStaff = null;
        double closestDistance = Double.MAX_VALUE;
        for (SystemInfo system : sheet.getSystems()) {
            final Staff candidate = system.getClosestStaff(center);
            if (candidate == null) continue;
            final double distance = Math.abs(
                    center.getY() - candidate.getFirstLine().yAt(center.getX()));
            if (distance < closestDistance) {
                closestDistance = distance;
                closestStaff = candidate;
            }
        }
        if (closestStaff == null || closestStaff.getPart() == null) return;
        final Measure measure = closestStaff.getPart().getMeasureAt(center, closestStaff);
        if (measure == null || measure.getStack() == null) return;
        final Page page = measure.getStack().getSystem().getPage();
        if (page == null) return;
        // 同一张图的不同乐章都可能从 P1、第 1 小节重新编号。
        // 合并前保留所属逻辑页，避免未识别符头的校正落到另一个乐章。
        final boolean segmented = sheet.getPages().size() > 1;
        if (!segmented && closestStaff.getPart().getLogicalPart() == null) return;
        final String number = segmented ? measure.getStack().getScoreId(0)
                : measure.getStack().getScoreId(page.getScore());
        if (number == null) return;
        final String partId = closestStaff.getPart().getPid();
        json.append(",\"measure\":{\"part_id\":\"")
                .append(escape(partId))
                .append("\",\"number\":\"")
                .append(escape(number))
                .append("\"");
        if (segmented) {
            json.append(",\"segment\":").append(page.getId());
            json.append(",\"ordinal\":").append(exportOrdinal(page, measure.getStack()));
        }
        json.append("}");
    }

    /** 多小节休止可能与下一小节同号。按 PartwiseBuilder 的导出顺序区分它们。 */
    static int exportOrdinal (Page page, MeasureStack target)
    {
        int ordinal = 0;
        for (SystemInfo system : page.getSystems()) {
            for (MeasureStack stack : system.getStacks()) {
                if (stack.isCautionary()) continue;
                if (stack == target) return ordinal + 1;
                // One printed rest emits a separate MusicXML measure for each silent bar.
                ordinal += stack.isMultiRest()
                        ? PartwiseBuilder.expandedMeasureCount(stack.getMultipleMeasureCount())
                        : 1;
            }
        }
        return 0;
    }

    static Area glyphArea (Glyph glyph)
    {
        final Area area = new Area();
        final Rectangle bounds = glyph.getBounds();
        for (int y = bounds.y; y < bounds.y + bounds.height; y++) {
            int start = -1;
            for (int x = bounds.x; x <= bounds.x + bounds.width; x++) {
                boolean ink = x < bounds.x + bounds.width && glyph.getRunTable() != null
                        && glyph.getRunTable().contains(new Point(x - bounds.x, y - bounds.y));
                if (ink && start < 0) start = x;
                else if (!ink && start >= 0) {
                    area.add(new Area(new Rectangle(start, y, x - start, 1)));
                    start = -1;
                }
            }
        }
        return area;
    }

    /**
     * Build the same pixel-precise hit area used by Audiveris selection.
     * <p>
     * Some restored inters have no persisted {@link Inter#getArea()} but do retain their glyph.
     * Calling {@link Inter#contains(Point)} also preserves specialized hit rules such as shared
     * note heads.
     */
    static Area hitArea (Inter inter,
                                 Rectangle bounds)
    {
        if (inter.getArea() != null && !inter.getArea().isEmpty()) {
            return inter.getArea();
        }

        final Area area = new Area();
        final int xMax = bounds.x + bounds.width;
        final int yMax = bounds.y + bounds.height;

        for (int y = bounds.y; y < yMax; y++) {
            int runStart = -1;

            for (int x = bounds.x; x <= xMax; x++) {
                final boolean contained = x < xMax && inter.contains(new Point(x, y));

                if (contained && runStart < 0) {
                    runStart = x;
                } else if (!contained && runStart >= 0) {
                    area.add(new Area(new Rectangle(runStart, y, x - runStart, 1)));
                    runStart = -1;
                }
            }
        }

        if (area.isEmpty() && inter.getGlyph() != null) {
            return glyphArea(inter.getGlyph());
        }

        return area;
    }

    static String svgPath (Area area)
    {
        if (area == null || area.isEmpty()) {
            // An empty semantic area must not become a bounding-box hit target.
            // Empty paths are non-rendering and non-clickable in the renderer.
            return "";
        }

        final StringBuilder path = new StringBuilder();
        final PathIterator iterator = area.getPathIterator(null, 0.5);
        final double[] values = new double[6];
        while (!iterator.isDone()) {
            final int segment = iterator.currentSegment(values);
            switch (segment) {
                case PathIterator.SEG_MOVETO ->
                    path.append('M').append(number(values[0])).append(' ')
                            .append(number(values[1]));
                case PathIterator.SEG_LINETO ->
                    path.append('L').append(number(values[0])).append(' ')
                            .append(number(values[1]));
                case PathIterator.SEG_QUADTO ->
                    path.append('Q').append(number(values[0])).append(' ')
                            .append(number(values[1])).append(' ')
                            .append(number(values[2])).append(' ')
                            .append(number(values[3]));
                case PathIterator.SEG_CUBICTO ->
                    path.append('C').append(number(values[0])).append(' ')
                            .append(number(values[1])).append(' ')
                            .append(number(values[2])).append(' ')
                            .append(number(values[3])).append(' ')
                            .append(number(values[4])).append(' ')
                            .append(number(values[5]));
                case PathIterator.SEG_CLOSE -> path.append('Z');
                default -> {
                }
            }
            iterator.next();
        }
        return path.toString();
    }

    private static String number (double value)
    {
        return String.format(java.util.Locale.ROOT, "%.2f", value);
    }

    static String escape (String value)
    {
        return value.replace("\\", "\\\\").replace("\"", "\\\"");
    }
}
