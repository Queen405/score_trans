export interface InlineScoreRect {
  x: number
  y: number
  width: number
  height: number
}

export interface InlineScoreOverlayStyle {
  left: string
  top: string
  width: string
  height: string
}

export interface InlineScoreEditorOptions {
  minWidth?: number
  minHeight?: number
  padding?: number
}

const EMPTY_STYLE: InlineScoreOverlayStyle = {
  left: '0px',
  top: '0px',
  width: '0px',
  height: '0px',
}

export function contentViewBox(
  content: InlineScoreRect,
  padding: number,
): InlineScoreRect {
  const safePadding = Math.max(0, padding)
  return {
    x: content.x - safePadding,
    y: content.y - safePadding,
    width: Math.max(0, content.width + safePadding * 2),
    height: Math.max(0, content.height + safePadding * 2),
  }
}

export function measureOverlayStyle(
  box: InlineScoreRect,
  viewBox: InlineScoreRect,
  renderedWidth: number,
): InlineScoreOverlayStyle {
  if (!isUsable(viewBox, renderedWidth)) return EMPTY_STYLE
  const scale = renderedWidth / viewBox.width
  const renderedHeight = renderedWidth * viewBox.height / viewBox.width
  const left = clamp((box.x - viewBox.x) * scale, 0, renderedWidth)
  const top = clamp((box.y - viewBox.y) * scale, 0, renderedHeight)
  const right = clamp(
    (box.x + box.width - viewBox.x) * scale,
    0,
    renderedWidth,
  )
  const bottom = clamp(
    (box.y + box.height - viewBox.y) * scale,
    0,
    renderedHeight,
  )
  return {
    left: `${left}px`,
    top: `${top}px`,
    width: `${Math.max(0, right - left)}px`,
    height: `${Math.max(0, bottom - top)}px`,
  }
}

export function measureEditorStyle(
  box: InlineScoreRect,
  viewBox: InlineScoreRect,
  renderedWidth: number,
  options: InlineScoreEditorOptions = {},
): InlineScoreOverlayStyle {
  if (!isUsable(viewBox, renderedWidth)) return EMPTY_STYLE
  const padding = Math.max(0, options.padding ?? 4)
  const renderedHeight = renderedWidth * viewBox.height / viewBox.width
  const scale = renderedWidth / viewBox.width
  const width = Math.min(
    Math.max(box.width * scale, options.minWidth ?? 0),
    Math.max(0, renderedWidth - padding * 2),
  )
  const height = Math.min(
    Math.max(box.height * scale, options.minHeight ?? 0),
    Math.max(0, renderedHeight - padding * 2),
  )
  const left = clamp(
    (box.x - viewBox.x) * scale,
    padding,
    Math.max(padding, renderedWidth - width - padding),
  )
  const top = clamp(
    (box.y - viewBox.y) * scale,
    padding,
    Math.max(padding, renderedHeight - height - padding),
  )
  return {
    left: `${left}px`,
    top: `${top}px`,
    width: `${width}px`,
    height: `${height}px`,
  }
}

function isUsable(viewBox: InlineScoreRect, renderedWidth: number): boolean {
  return Number.isFinite(renderedWidth)
    && renderedWidth > 0
    && Number.isFinite(viewBox.width)
    && viewBox.width > 0
    && Number.isFinite(viewBox.height)
    && viewBox.height > 0
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}
