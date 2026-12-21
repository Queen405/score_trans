const components = {
  pageNumber: {
    jumpToPage: '输入页码，按回车跳转',
    invalidPage: '页码无效',
  },
  jianpuEditor: {
    sourcePage: '源码页码',
    measureRange: '{range} 小节',
    singleMeasure: '第 {n} 小节',
    initialMeasureLabel: '修改起始小节号',
    initialMeasurePlaceholder: '起始小节号',
    firstPageMeasureAria: '第一页起始小节号',
    noBatchPlaceholder: '点击左上角「+」新建简谱，或打开历史批次。',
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
    transposing: '转调中…',
    skipSyntaxError: '简谱有语法错误，自动转调已跳过',
    skipUnresolvableKeyChange: '删除调号无法自动转调，请直接把调号改写成新调',
    sheetChangedDuringTranspose: '转调期间谱面已变更，请检查当前编辑后重试',
    skipFallback: '自动转调已跳过：{reason}',
    noTransposedText: '自动转调未返回谱面文本',
    transposeFailed: '自动转调失败：{detail}',
    transposeIncomplete: '自动转调未完成：{detail}',
  },
  aiAssistant: {
    assistant: 'AI 助手',
    conversations: '对话',
    confirmDeleteSession: '删除这段对话？',
    emptyConversations: '暂无对话',
    history: '历史',
    thinkMasterTitle: '下一次请求：开启时使用最高思考档位，关闭时禁用思考',
    thinking: '思考',
    collapse: '收起',
    emptyHint: '可以问我软件用法、报错原因，也可以一起校对简谱。',
    questions: {
      start: '怎么把五线谱转成简谱？',
      recognition: '识别失败怎么排查？',
      layout: '如何调整每行小节数？',
      export: '怎么导出整份 PDF？',
    },
    troubleshoot: '排查本页报错',
    troubleshootHint: '仅填入页码和错误摘要，不附带简谱或原始日志。确认后再发送。',
    issueQuestion: '当前批次第 {n} 页处理失败。{reason}请帮我判断原因，告诉我先检查什么、在哪里调整以及如何复测。',
    timeout: 'Audiveris 识别超时。',
    parts: '无法合并 Audiveris 乐章，声部数量不一致。',
    width: '渲染时第 {n} 小节符号超出页面可用宽度。',
    signal: '技术详情中出现了「{signal}」。',
    inputPlaceholder: '问点什么...',
    stopGenerate: '停止生成',
    deleted: '已删除',
    thinkCollapse: '收起深度思考',
    thinkExpand: '展开深度思考',
    attachCurrentJianpu: '附带当前简谱',
    attachPageUnavailable: '无法在编辑器正文中定位当前页。请确认分页标记，或取消附带简谱后发送。',
    attachWithPage: '（第 {current}/{total} 页）',
    attachPageWithName: '（第 {current}/{total} 页 · {name}）',
    attachWithName: '（{name}）',
  },
  fileUploader: {
    dragHint: '点击或拖拽文件到此处',
    processing: '正在解析...',
    uploading: '正在上传...',
    supportFormats: '支持多选 · PDF / PNG / JPG / TIF / MusicXML',
    uploadingLog: '正在上传：{name}',
    uploadSuccessLog: '上传成功：{name}',
    uploadFailedRetry: '上传失败，请重试',
  },
  jianpuPlayer: {
    generatingMidi: '生成 MIDI 中…',
    loadingAudio: '正在加载钢琴音源…',
    noSourceMap: '无谱面定位信息',
    tempo: '速度',
    playbackRate: '播放倍率',
    volume: '音量',
    midiTitle: '简谱',
    syntaxErrorCannotGenerate: '存在无法安全容错的语法错误：{detail}',
    noPlayableNotes: '没有可试听的音符，请检查简谱。',
    mutedPlayback: '试听已静音以下错误小节：{locations}',
    mutedLane: '第 {page} 页、第 {part} 声部{name}、第 {measure} 小节、第 {lane} 声线',
    mutedLaneSeparator: '；',
    midiLoadFailed: '播放资源加载失败：{detail}',
  },
  publicationPreview: {
    done: '完成',
    fitPage: '适应',
    fitPageTitle: '适应完整页面',
    hideOcrOverlay: '隐藏 OCR 文字叠加',
    showOcrOverlay: '显示 OCR 文字叠加',
    ocrOverlay: 'OCR叠加',
    noSvg: '暂无 SVG',
    svgLoadFailed: 'SVG 加载失败',
  },
  originalPreview: {
    uploadHint: '上传图片或 PDF 后对照原始五线谱',
    fitWindowTitle: '适应窗口',
    fit: '适应',
    toggleOverlayTitle: '切换识别结果叠加',
    overlay: '叠加',
    clickableElementLabel: '可点击识别元素',
    noteNotMapped: '该音符未能进入识别结果，无法定位到简谱',
    unknownError: '未知错误',
    sourceLoadFailedLog: '原始谱面加载失败（{name}）：{msg}',
    sourceLoadFailed: '原始谱面加载失败：{msg}',
  },
  liveJianpuPreview: {
    rendering: '渲染中…',
    inputHint: '输入简谱后自动预览当前小节',
    showLastPreview: '显示上次成功预览。',
  },
  logPanel: {
    noLog: '暂无日志',
  },
  syntaxDiagnosticPanel: {
    checking: '检查中…',
    noIssue: '未发现语法问题',
    noIssueWarningsHidden: '未发现语法问题（时值警告已隐藏）',
    measureLabel: '第 {n} 小节',
  },
}

export default components
