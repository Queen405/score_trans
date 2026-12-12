import type { RenderPageMeasureBox } from './contracts'

export type {
  LiveJianpuSvgRequest,
  LiveJianpuSvgResponse,
  A4LayoutRequest,
  AccidentalMode,
  AiChatMessage,
  AiChatRequest,
  AiChatResponse,
  AiChatSession,
  AiTranscribeRequest,
  AiTranscribeResponse,
  AiTranscribedPage,
  BatchRenderPageRequest,
  BatchRenderRequest,
  BatchRenderResponse,
  CacheCleanupResponse,
  CorrectableEntityDTO,
  SuspiciousGlyphDTO,
  CorrectionRequest,
  CorrectionResponse,
  EntitiesResponse,
  ExportMidiRequest,
  ExportMidiTextRequest,
  ExportMidiTextResponse,
  MutedPlaybackLane,
  ExportMusicXmlRequest,
  ExportMusicXmlTextRequest,
  ExportResponse,
  FinalOutputRequest,
  FinalOutputResponse,
  HistoryBatch,
  HistoryBatchJianpuTextUpdateRequest,
  HistoryBatchListItem,
  HistoryBatchPageOrderRequest,
  HistoryBatchRenderStateResponse,
  HistoryBatchRenderStateUpdateRequest,
  HistoryBatchSaveRequest,
  HistoryCreateRequest,
  HistoryDisplayName,
  HistoryPage,
  HistoryPageUpdateRequest,
  InstrumentProfile,
  InstrumentProfileCatalog,
  JianpuRekeyRequest,
  JianpuRekeyResponse,
  RekeyAnchorMapping,
  JianpuSnapshotItem,
  LlmProviderOption,
  MeasureNumberMode,
  MeasuresPerSystem,
  MusicXmlBatchConvertRequest,
  MusicXmlBatchConvertResponse,
  MusicXmlBatchPage,
  MusicXmlToJianpuRequest,
  MusicXmlToJianpuResponse,
  NormalizeJianpuTextRequest,
  NormalizeJianpuTextResponse,
  PerformanceMarkCatalogItem,
  PipelineByFileIdRequest,
  PipelineResponse,
  PolyphonyMode,
  RecognizeResponse,
  RenderedSvgPage,
  RenderJianpuSvgRequest,
  RenderJianpuSvgResponse,
  RenderJianpuTextSvgRequest,
  RenderJianpuTextSvgResponse,
  RenderPageMeasureRange,
  RenderPageMeasureBox,
  RenderPageOcrText,
  SettingsResponse,
  SettingsUpdateRequest,
  SyntaxDiagnostic,
  LyricLineSummary,
  SyntaxValidateRequest,
  SyntaxValidateResponse,
  SheetEntitiesDTO,
  TaskStatusEvent,
  TaskResultResponse,
  TaskBatchStatusResponse,
  SourceTextAttachment,
  SyntaxExample,
  TargetKey,
  TaskSubmitResponse,
  TextAnchor,
  TextPlacementAnchor,
  RenderedTextBlock,
  UploadPage,
  UploadResponse,
} from './contracts'

export type ThemeMode = 'dark' | 'light' | 'system'

export interface PublicationMeasureEdit {
  box: RenderPageMeasureBox
  original: string
  draft: string
}

export interface StoragePaths {
  dataDir: string
  cacheDir: string
  configPath: string
}

export interface LogEntry {
  id: number
  timestamp: number
  level: 'info' | 'warn' | 'error'
  message: import('../i18n/notice').Notice
}

export interface UploadedInputPage {
  inputFileId: string
  inputFileName: string
  sourceDocumentFileId: string
  sourceDocumentName: string
  sourcePageIndex: number
  sourceRotation: 0 | 90 | 180 | 270
}
