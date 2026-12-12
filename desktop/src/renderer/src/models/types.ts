import type { RenderPageMeasureBox } from './contracts'

export type * from './contracts'

export type ThemeMode = 'dark' | 'light' | 'system'

export interface PublicationMeasureEdit {
  box: RenderPageMeasureBox
  original: string
  draft: string
}

export interface LogEntry {
  id: number
  timestamp: string
  level: 'info' | 'warn' | 'error'
  message: string
}

export interface UploadedInputPage {
  inputFileId: string
  inputFileName: string
  sourceDocumentFileId: string
  sourceDocumentName: string
  sourcePageIndex: number
  sourceRotation: 0 | 90 | 180 | 270
}
