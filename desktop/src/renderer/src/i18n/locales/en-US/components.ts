import type zhComponents from '../zh-CN/components'

const components: typeof zhComponents = {
  pageNumber: {
    jumpToPage: 'Enter a page number and press Enter to jump',
    invalidPage: 'Invalid page',
  },
  jianpuEditor: {
    sourcePage: 'Source page number',
    measureRange: 'Measures {range}',
    singleMeasure: 'Measure {n}',
    initialMeasureLabel: 'Starting measure number',
    initialMeasurePlaceholder: 'Start measure',
    firstPageMeasureAria: 'First page starting measure',
    noBatchPlaceholder: 'Click + to create a score, or open a batch from history.',
    placeholder: `// @page 1 name="japanese_noue_bushi_shamisen_a4"
// @part 1 name="Voice"
title = Noue-Bushi
tempo = 120
1=C
4/4
1' q3' q3' q2' q2' q1' q1' |
h2' h2' |
1' q3' q3' q2' q2' q1' q2' |
6 q1' q6 h5 |
5 q5. s4 2 2 |
4 5 6 6 |
5 1' 5. q4 |
q2 q2 q2 q1 h2 |`,
    transposing: 'Transposing…',
    skipSyntaxError: 'Jianpu has syntax errors; auto-transpose skipped',
    skipUnresolvableKeyChange: 'Removing the key signature cannot be auto-transposed; rewrite it to the new key directly',
    sheetChangedDuringTranspose: 'Score changed during transpose; check your edit and retry',
    skipFallback: 'Auto-transpose skipped: {reason}',
    noTransposedText: 'Auto-transpose returned no score text',
    transposeFailed: 'Auto-transpose failed: {detail}',
    transposeIncomplete: 'Auto-transpose not finished: {detail}',
  },
  aiAssistant: {
    assistant: 'AI Assistant',
    conversations: 'Conversations',
    confirmDeleteSession: 'Delete this conversation?',
    emptyConversations: 'No conversations',
    history: 'History',
    thinkMasterTitle: 'Use maximum thinking for the next request when checked',
    thinking: 'Thinking',
    collapse: 'Collapse',
    emptyHint: 'Ask how to use Score Trans, troubleshoot an error, or review your Jianpu.',
    questions: {
      start: 'How do I convert staff notation to Jianpu?',
      recognition: 'How do I troubleshoot recognition failures?',
      layout: 'How do I change measures per system?',
      export: 'How do I export the full PDF?',
    },
    troubleshoot: 'Troubleshoot this page',
    troubleshootHint: 'Draft a question with the page number and error summary. No score or raw log is attached. Review before sending.',
    issueQuestion: 'Processing failed on page {n} of the current batch. {reason} What should I check first, where can I adjust it, and how can I verify the result?',
    timeout: 'Audiveris recognition timed out.',
    parts: 'Audiveris movement merge failed with a part count mismatch.',
    width: 'Render failed because measure {n} exceeds the available page width.',
    signal: 'The technical details mention “{signal}”.',
    inputPlaceholder: 'Ask something...',
    stopGenerate: 'Stop generating',
    deleted: 'Deleted',
    thinkCollapse: 'Collapse deep thinking',
    thinkExpand: 'Expand deep thinking',
    attachCurrentJianpu: 'Attach current Jianpu',
    attachPageUnavailable: 'The current page could not be located in the editor. Check the page markers or send without the attachment.',
    attachWithPage: ' (page {current}/{total})',
    attachPageWithName: ' (page {current}/{total} · {name})',
    attachWithName: ' ({name})',
  },
  fileUploader: {
    dragHint: 'Click or drag files here',
    processing: 'Parsing...',
    uploading: 'Uploading...',
    supportFormats: 'Multiple files supported · PDF / PNG / JPG / TIF / MusicXML',
    uploadingLog: 'Uploading: {name}',
    uploadSuccessLog: 'Upload succeeded: {name}',
    uploadFailedRetry: 'Upload failed, please retry',
  },
  jianpuPlayer: {
    generatingMidi: 'Generating MIDI…',
    loadingAudio: 'Loading piano samples…',
    noSourceMap: 'No score positioning',
    tempo: 'Tempo',
    playbackRate: 'Playback rate',
    volume: 'Volume',
    midiTitle: 'Jianpu',
    syntaxErrorCannotGenerate: 'Playback cannot safely recover from this syntax error: {detail}',
    noPlayableNotes: 'No playable notes. Please check the score.',
    mutedPlayback: 'Playback muted these invalid measures: {locations}',
    mutedLane: 'Page {page}, part {part}{name}, measure {measure}, voice {lane}',
    mutedLaneSeparator: '; ',
    midiLoadFailed: 'Playback resources failed to load: {detail}',
  },
  publicationPreview: {
    done: 'Done',
    fitPage: 'Fit',
    fitPageTitle: 'Fit the complete page',
    hideOcrOverlay: 'Hide OCR text overlay',
    showOcrOverlay: 'Show OCR text overlay',
    ocrOverlay: 'OCR Overlay',
    noSvg: 'No SVG',
    svgLoadFailed: 'SVG failed to load',
  },
  originalPreview: {
    uploadHint: 'Upload an image or PDF to compare with the original score',
    fitWindowTitle: 'Fit to window',
    fit: 'Fit',
    toggleOverlayTitle: 'Toggle recognition overlay',
    overlay: 'Overlay',
    clickableElementLabel: 'Clickable recognition elements',
    noteNotMapped: 'This note is not in the recognition result and cannot be mapped to Jianpu',
    unknownError: 'Unknown error',
    sourceLoadFailedLog: 'Original score failed to load ({name}): {msg}',
    sourceLoadFailed: 'Original score failed to load: {msg}',
  },
  liveJianpuPreview: {
    rendering: 'Rendering…',
    inputHint: 'Enter Jianpu to preview the current measure',
    showLastPreview: 'Showing the last successful preview.',
  },
  logPanel: {
    noLog: 'No logs',
  },
  syntaxDiagnosticPanel: {
    checking: 'Checking…',
    noIssue: 'No syntax issues found',
    noIssueWarningsHidden: 'No syntax issues found (duration warnings hidden)',
    measureLabel: 'Measure {n}',
  },
}

export default components
