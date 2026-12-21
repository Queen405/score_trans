import type { ProviderKind, SettingsDraft } from '../../stores/settingsDraft'
import type { LlmProviderOption } from '../../models/types'
import type { JianpuGapPixelField, JianpuLayoutConfig } from '../../utils/jianpuLayout'
import zh from '../../i18n/locales/zh-CN/settings'
import en from '../../i18n/locales/en-US/settings'

export const categories = {
  services: 'services',
  'tools-storage': 'toolsStorage',
  conversion: 'conversion',
  'jianpu-layout': 'jianpuLayout',
  appearance: 'appearance',
} as const
export type SettingsCategory = keyof typeof categories
export const providerKinds: ProviderKind[] = ['ocr', 'ai', 'assistant']
const deepSeek = { name: 'DeepSeek', keys: 'https://platform.deepseek.com/api_keys' }
const providers = new Map<string, { name: string; keys: string; section?: string }>([
  ['siliconflow_deepseek_ocr', {
    name: 'SiliconFlow', keys: 'https://cloud.siliconflow.cn/me/account/ak', section: 'ai-key-siliconflow',
  }],
  ['agnes_3_0_flash', {
    name: 'Agnes', keys: 'https://platform.agnes-ai.com/', section: 'ai-key-agnes',
  }],
  ['sensenova_6_8_flash', { name: 'SenseNova', keys: 'https://www.sensenova.cn/token-plan' }],
  ['deepseek_official_ocr', deepSeek],
  ['deepseek_official_vision', deepSeek],
  ['deepseek_official_assistant', deepSeek],
])

export function englishProviderName(option: LlmProviderOption) {
  return providers.get(option.id)?.name ?? option.label
}

export function providerKeyLinks(id: string, language: string) {
  const provider = providers.get(id)
  const prefix = language === 'en-US' ? '/en' : ''
  return {
    keys: provider?.keys,
    guide: `https://www.score-trans.com${prefix}/manual/ai#${provider?.section ?? 'ai-config'}`,
  }
}

// Layout controls use the public layout field names in both the batch and global editors.
export const layoutGroups = {
  layoutPage: {
    jianpu_measures_per_system: 'measuresPerSystem',
    jianpu_balance_systems: 'pageSpacing',
    jianpu_page_fill_percent: 'pageFill',
    jianpu_content_scale_percent: 'contentScale',
    jianpu_margin_top_mm: 'marginTop',
    jianpu_margin_bottom_mm: 'marginBottom',
    jianpu_margin_left_mm: 'marginLeft',
    jianpu_margin_right_mm: 'marginRight',
    jianpu_header_gap_mm: 'headerGap',
    jianpu_footer_protection_mm: 'footerProtection',
  },
  layoutTypography: {
    jianpu_note_font: 'noteFont',
    jianpu_note_weight: 'noteWeight',
    jianpu_note_size_percent: 'noteSize',
    jianpu_lyric_size_percent: 'lyricSize',
    jianpu_title_size_percent: 'titleSize',
    jianpu_annotation_size_percent: 'annotationSize',
  },
  layoutVoices: {
    jianpu_system_gap_px: 'systemGap',
    jianpu_part_gap_px: 'partGap',
    jianpu_voice_gap_px: 'voiceGap',
  },
  layoutLyrics: {
    jianpu_lyric_line_gap_px: 'lyricLineGap',
    jianpu_lyric_note_gap_px: 'lyricNoteGap',
  },
  layoutRhythm: {
    jianpu_break_beams_at_beat: 'breakBeamsAtBeat',
    jianpu_short_note_gap_percent: 'shortNoteGap',
    jianpu_beat_gap_percent: 'beatGap',
  },
} as const satisfies Record<string, Partial<Record<keyof JianpuLayoutConfig, keyof typeof zh.appearance>>>

type KeysOfUnion<T> = T extends unknown ? keyof T : never
export type LayoutField = KeysOfUnion<(typeof layoutGroups)[keyof typeof layoutGroups]>
type DraftKey = Exclude<keyof SettingsDraft, 'providers' | 'jianpuGapPixels'>
type ProviderField = 'provider' | 'model' | 'apiKey'
export type SettingId = DraftKey | LayoutField | ProviderField | 'cacheUsage'
type Labels = typeof zh
type LabelKey = { [K in keyof Labels]: `${K}.${keyof Labels[K] & string}` }[keyof Labels]

export interface Setting {
  id: SettingId
  label: LabelKey
  keywords?: string
}

export type EngineTab = 'audiveris' | 'copista' | 'general'

export interface SettingsGroup {
  engineTab?: EngineTab
  category: SettingsCategory
  title: LabelKey
  provider?: ProviderKind
  fields: Setting[]
}

export const layoutSections = Object.entries(layoutGroups).map(([name, controls]) => ({
  title: ('appearance.' + name) as LabelKey,
  fields: Object.entries(controls).map(([key, label]) => ({
    id: key as LayoutField, label: `appearance.${label}` as const,
  })),
}))

const services: SettingsGroup[] = providerKinds.map(provider => ({
  category: 'services',
  title: `service.${provider}`,
  provider,
  fields: [
    { id: 'provider', label: 'service.provider' },
    { id: 'model', label: 'service.currentModel' },
    { id: 'apiKey', label: 'service.apiKey', keywords: 'token key 令牌' },
  ],
}))

export const settingsGroups: SettingsGroup[] = [
  ...services,
  { category: 'tools-storage', engineTab: 'audiveris', title: 'tools.runtime', fields: [
    { id: 'audiverisPath', label: 'tools.audiveris', keywords: 'jar gradlew 识别程序 五线谱' },
    { id: 'javaHome', label: 'tools.javaHome', keywords: 'JDK 25' },
  ] },
  { category: 'tools-storage', engineTab: 'copista', title: 'tools.copista', fields: [
    { id: 'copistaAttention', label: 'tools.copistaAttention' },
    { id: 'copistaConfidence', label: 'tools.copistaConfidence' },
    { id: 'copistaCandidates', label: 'tools.copistaCandidates', keywords: terms('tools.copistaCandidateFloor').join(' ') },
  ] },
  { category: 'tools-storage', engineTab: 'audiveris', title: 'tools.performance', fields: [
    { id: 'audiverisMaxHeap', label: 'tools.maxHeap', keywords: 'JVM Java RAM GB' },
    { id: 'audiverisStepTimeoutSeconds', label: 'tools.stepTimeout', keywords: '时限 秒' },
    { id: 'audiverisScanExtraCandidates', label: 'tools.scanExtraCandidates', keywords: '符头 编辑标记 notehead' },
  ] },
  { category: 'tools-storage', engineTab: 'audiveris', title: 'tools.images', fields: [
    { id: 'audiverisMaxPixelCount', label: 'tools.pixelLimit', keywords: '尺寸 大图' },
    { id: 'audiverisBinarizationThreshold', label: 'tools.binarizationMode', keywords: '黑白' },
    { id: 'audiverisAutoUpscale', label: 'tools.autoUpscale' },
    { id: 'audiverisMinImageEdge', label: 'tools.minImageEdge' },
  ] },
  { category: 'tools-storage', engineTab: 'general', title: 'tools.common', fields: [
    { id: 'pdfUploadDpi', label: 'tools.pdfDpiMode', keywords: 'DPI PNG' },
    { id: 'omrMaxParallelPages', label: 'tools.omrMaxParallelPages', keywords: '并发 parallel' },
  ] },
  { category: 'conversion', title: 'conversion.jianpuRules', fields: [
    { id: 'targetKey', label: 'conversion.jianpuKey', keywords: '调号 MusicXML' },
    { id: 'accidentalMode', label: 'conversion.accidentalMode', keywords: '升号 降号 sharp flat' },
    { id: 'measureNumberMode', label: 'conversion.measureNumber', keywords: '行首 隐藏' },
    { id: 'polyphonyMode', label: 'conversion.polyphony', keywords: '复调 多声部 合并 保留' },
    { id: 'enableOmrOcr', label: 'conversion.enableOmrOcr', keywords: 'OCR 歌词' },
  ] },
  { category: 'conversion', title: 'conversion.review', fields: [
    { id: 'aiReviewEnabled', label: 'conversion.reviewEnabled', keywords: '五线谱 小节 悬浮 选中 AI proofreading' },
    { id: 'aiReviewThinking', label: 'conversion.reviewThinking', keywords: 'AI 校对 思考 推理 thinking reasoning DeepSeek 校对思考强度 low high' },
    { id: 'aiReviewConcurrency', label: 'conversion.reviewConcurrency', keywords: 'AI 校对 并发 并行 parallel' },
  ] },
  { category: 'conversion', title: 'conversion.editor', fields: [
    { id: 'jianpuSyntaxHighlight', label: 'conversion.syntaxHighlight', keywords: '代码配色' },
    { id: 'jianpuMeasureDurationCheck', label: 'conversion.measureDurationCheck', keywords: '时值警告 节拍' },
    { id: 'jianpuAutoTranspose', label: 'conversion.autoTranspose' },
  ] },
  { category: 'conversion', title: 'conversion.export', fields: [
    { id: 'outputDir', label: 'conversion.defaultExport', keywords: '路径 导出位置 path' },
  ] },
  { category: 'conversion', title: 'storage.location', fields: [
    { id: 'dataDir', label: 'storage.userData', keywords: '文件位置 路径 历史 目录 path history' },
    { id: 'cacheDir', label: 'storage.cache', keywords: '路径 临时文件 path' },
    { id: 'cacheUsage', label: 'storage.management', keywords: '清理 占用 clear usage' },
  ] },
  ...layoutSections.map(section => ({ ...section, category: 'jianpu-layout' as const })),
  { category: 'appearance', title: 'appearance.language', fields: [
    { id: 'locale', label: 'appearance.displayLanguage', keywords: '简体中文 英语 英文 English Chinese' },
  ] },
  { category: 'appearance', title: 'appearance.startup', fields: [
    { id: 'startupPage', label: 'appearance.startupPage', keywords: '首页 默认 工作台 识别 界面 workbench convert recognize home' },
  ] },
  { category: 'appearance', title: 'appearance.theme', fields: [
    { id: 'themeMode', label: 'appearance.themeMode', keywords: '浅色 深色 深浅 暗色 跟随系统 dark light system' },
  ] },
  { category: 'appearance', title: 'appearance.overlay', fields: [
    { id: 'showRecognitionOverlay', label: 'appearance.recognitionOverlay' },
    { id: 'showOcrOverlay', label: 'appearance.ocrOverlay' },
  ] },
]

export function isLayoutField(id: SettingId): id is LayoutField {
  return id.startsWith('jianpu_')
}

export function isPixelGap(id: SettingId): id is JianpuGapPixelField {
  return id.endsWith('_gap_px')
}

function terms(key: LabelKey) {
  const [section, field] = key.split('.') as [keyof Labels, string]
  return [zh, en].map(dict => Reflect.get(dict[section], field) as string)
}

// Only pass display names and paths to the index. API keys never participate in search.
export function visibleSettings(
  category: SettingsCategory, query: string,
  providerNames: (kind: ProviderKind) => string[] = () => [],
  paths?: Pick<SettingsDraft, 'audiverisPath' | 'javaHome' | 'outputDir' | 'dataDir' | 'cacheDir'>,
): SettingsGroup[] {
  const words = query.toLowerCase().trim().split(/\s+/)
  if (!words[0]) return settingsGroups.filter(g => g.category === category)
  return settingsGroups.flatMap(group => {
    const shared = [
      ...terms(`category.${categories[group.category]}`),
      ...terms(group.title),
      ...(group.provider ? providerNames(group.provider) : []),
    ]
    const fields = group.fields.filter(field => {
      const path = paths && Object.hasOwn(paths, field.id) ? paths[field.id as keyof typeof paths] : ''
      const text = [...shared, ...terms(field.label), field.id, field.keywords, path].join(' ').toLowerCase()
      return words.every(word => text.includes(word))
    })
    return fields.length ? [{ ...group, fields }] : []
  })
}
