import { computed } from 'vue'
import type { Component } from 'vue'
import {
  AppsOutline,
  ColorWandOutline,
  CreateOutline,
  FlashOutline,
  InformationCircleOutline,
  ListOutline,
  MusicalNotesOutline,
  TextOutline,
  TimerOutline,
} from '@vicons/ionicons5'
import { t } from '../i18n'

export type SectionId =
  | 'quick-start'
  | 'metadata'
  | 'notes'
  | 'duration'
  | 'measures'
  | 'expression'
  | 'lyrics'
  | 'performance-marks'
  | 'quick-reference'
interface DocSection {
  id: SectionId
  label: string
  icon: Component
}

interface SyntaxEntry {
  syntax: string
  name: string
  description: string
  keywords?: string[]
}

interface SyntaxSection {
  id: SectionId
  title: string
  kicker: string
  entries: SyntaxEntry[]
}


/** 按当前界面语言生成章节、速查条目和搜索所需的关键词。 */
export function useSyntaxSections() {
  const docSections = computed<DocSection[]>(() => [
    {
      id: 'quick-start',
      label: t('syntax.section.quickStart'),
      icon: FlashOutline,
    },
    {
      id: 'metadata',
      label: t('syntax.section.metadata'),
      icon: InformationCircleOutline,
    },
    {
      id: 'notes',
      label: t('syntax.section.notes'),
      icon: MusicalNotesOutline,
    },
    {
      id: 'duration',
      label: t('syntax.section.duration'),
      icon: TimerOutline,
    },
    {
      id: 'measures',
      label: t('syntax.section.measures'),
      icon: AppsOutline,
    },
    {
      id: 'expression',
      label: t('syntax.section.expression'),
      icon: CreateOutline,
    },
    {
      id: 'lyrics',
      label: t('syntax.section.lyrics'),
      icon: TextOutline,
    },
    {
      id: 'performance-marks',
      label: t('syntax.section.performanceMarks'),
      icon: ColorWandOutline,
    },
    {
      id: 'quick-reference',
      label: t('syntax.section.quickReference'),
      icon: ListOutline,
    },
  ])

  const syntaxSections = computed<SyntaxSection[]>(() => [
    {
      id: 'metadata',
      title: t('syntax.sections.metadata.title'),
      kicker: t('syntax.sections.metadata.kicker'),
      entries: [
        { syntax: '1=C', name: t('syntax.entries.metadata.keySignature.name'), description: t('syntax.entries.metadata.keySignature.desc') },
        { syntax: '4/4', name: t('syntax.entries.metadata.timeSignature.name'), description: t('syntax.entries.metadata.timeSignature.desc') },
        { syntax: '1=G', name: t('syntax.entries.metadata.midwayKeyChange.name'), description: t('syntax.entries.metadata.midwayKeyChange.desc') },
        { syntax: '3/4', name: t('syntax.entries.metadata.midwayMeterChange.name'), description: t('syntax.entries.metadata.midwayMeterChange.desc') },
        { syntax: 'title=Name', name: t('syntax.entries.metadata.title.name'), description: t('syntax.entries.metadata.title.desc') },
        {
          syntax: 'instrument=erhu',
          name: t('syntax.entries.metadata.instrument.name'),
          description: t('syntax.entries.metadata.instrument.desc'),
          keywords: ['普通', '二胡', '阮', '古筝', '中阮', 'zhongruan'],
        },
        { syntax: 'tempo=120', name: t('syntax.entries.metadata.tempo.name'), description: t('syntax.entries.metadata.tempo.desc') },
        { syntax: 'tempo=80', name: t('syntax.entries.metadata.midwayTempo.name'), description: t('syntax.entries.metadata.midwayTempo.desc') },
        { syntax: '// @part 1 name="右手"', name: t('syntax.entries.metadata.partMarker.name'), description: t('syntax.entries.metadata.partMarker.desc') },
        { syntax: '// @page 1 name="p1.png"', name: t('syntax.entries.metadata.pageMarker.name'), description: t('syntax.entries.metadata.pageMarker.desc') },
      ],
    },
    {
      id: 'notes',
      title: t('syntax.sections.notes.title'),
      kicker: t('syntax.sections.notes.kicker'),
      entries: [
        { syntax: '1–7', name: t('syntax.entries.notes.scaleDegree.name'), description: t('syntax.entries.notes.scaleDegree.desc') },
        { syntax: '0', name: t('syntax.entries.notes.rest.name'), description: t('syntax.entries.notes.rest.desc') },
        { syntax: 'w0', name: t('syntax.entries.notes.measureRest.name'), description: t('syntax.entries.notes.measureRest.desc') },
        { syntax: 'w0 |*8', name: t('syntax.entries.notes.multiMeasureRest.name'), description: t('syntax.entries.notes.multiMeasureRest.desc') },
        { syntax: "1'  2'", name: t('syntax.entries.notes.octaveUp.name'), description: t('syntax.entries.notes.octaveUp.desc') },
        { syntax: '1,  2,', name: t('syntax.entries.notes.octaveDown.name'), description: t('syntax.entries.notes.octaveDown.desc') },
        { syntax: '#1  b7', name: t('syntax.entries.notes.accidentalSharpFlat.name'), description: t('syntax.entries.notes.accidentalSharpFlat.desc') },
        { syntax: 'x4  bb7', name: t('syntax.entries.notes.doubleAccidental.name'), description: t('syntax.entries.notes.doubleAccidental.desc') },
        { syntax: 'n4  ♮4', name: t('syntax.entries.notes.natural.name'), description: t('syntax.entries.notes.natural.desc') },
        { syntax: 'qs1  qf2', name: t('syntax.entries.notes.quarterAccidental.name'), description: t('syntax.entries.notes.quarterAccidental.desc') },
        { syntax: 'tqs3  tqf4', name: t('syntax.entries.notes.threeQuarterAccidental.name'), description: t('syntax.entries.notes.threeQuarterAccidental.desc') },
      ],
    },
    {
      id: 'duration',
      title: t('syntax.sections.duration.title'),
      kicker: t('syntax.sections.duration.kicker'),
      entries: [
        { syntax: 'w1', name: t('syntax.entries.duration.whole.name'), description: t('syntax.entries.duration.whole.desc') },
        { syntax: 'h1', name: t('syntax.entries.duration.half.name'), description: t('syntax.entries.duration.half.desc') },
        { syntax: '1', name: t('syntax.entries.duration.quarter.name'), description: t('syntax.entries.duration.quarter.desc') },
        { syntax: 'q1', name: t('syntax.entries.duration.eighth.name'), description: t('syntax.entries.duration.eighth.desc') },
        { syntax: 's1', name: t('syntax.entries.duration.sixteenth.name'), description: t('syntax.entries.duration.sixteenth.desc') },
        { syntax: 'd1', name: t('syntax.entries.duration.thirtySecond.name'), description: t('syntax.entries.duration.thirtySecond.desc') },
        { syntax: 'dd1', name: t('syntax.entries.duration.sixtyFourth.name'), description: t('syntax.entries.duration.sixtyFourth.desc') },
        { syntax: 'ddd1  dddd1  ddddd1', name: t('syntax.entries.duration.shorter.name'), description: t('syntax.entries.duration.shorter.desc') },
        { syntax: '5.', name: t('syntax.entries.duration.dotted.name'), description: t('syntax.entries.duration.dotted.desc') },
        { syntax: '1-  /  1--', name: t('syntax.entries.duration.fermata.name'), description: t('syntax.entries.duration.fermata.desc') },
        { syntax: '5~  /  ~5', name: t('syntax.entries.duration.tie.name'), description: t('syntax.entries.duration.tie.desc') },
        { syntax: '$123$', name: t('syntax.entries.duration.triplet.name'), description: t('syntax.entries.duration.triplet.desc') },
        { syntax: '$1 2 3$', name: t('syntax.entries.duration.tripletSpaced.name'), description: t('syntax.entries.duration.tripletSpaced.desc') },
        { syntax: '$1234$', name: t('syntax.entries.duration.quadruplet.name'), description: t('syntax.entries.duration.quadruplet.desc') },
        { syntax: '2/3$q1. s2$', name: t('syntax.entries.duration.tupletDuration.name'), description: t('syntax.entries.duration.tupletDuration.desc') },
        { syntax: '1/3$1$', name: t('syntax.entries.duration.fractionalEvent.name'), description: t('syntax.entries.duration.fractionalEvent.desc') },
        { syntax: '(1 2)', name: t('syntax.entries.duration.slur.name'), description: t('syntax.entries.duration.slur.desc') },
      ],
    },
    {
      id: 'measures',
      title: t('syntax.sections.measures.title'),
      kicker: t('syntax.sections.measures.kicker'),
      entries: [
        { syntax: '[1+3+5]', name: t('syntax.entries.measures.chord.name'), description: t('syntax.entries.measures.chord.desc') },
        { syntax: 'q[1+3+5]', name: t('syntax.entries.measures.chordDuration.name'), description: t('syntax.entries.measures.chordDuration.desc') },
        { syntax: '|', name: t('syntax.entries.measures.barline.name'), description: t('syntax.entries.measures.barline.desc') },
        { syntax: '||', name: t('syntax.entries.measures.doubleBarline.name'), description: t('syntax.entries.measures.doubleBarline.desc') },
        { syntax: '12: 1 2 3 4 |', name: t('syntax.entries.measures.measureLabel.name'), description: t('syntax.entries.measures.measureLabel.desc') },
        { syntax: '{1.} 1 2 3 4 | {.}', name: t('syntax.entries.measures.endingClose.name'), description: t('syntax.entries.measures.endingClose.desc') },
        { syntax: '{1.} 1 2 3 4 | {~.}', name: t('syntax.entries.measures.endingOpenRight.name'), description: t('syntax.entries.measures.endingOpenRight.desc') },
        { syntax: '|:  :|', name: t('syntax.entries.measures.repeat.name'), description: t('syntax.entries.measures.repeat.desc') },
        { syntax: '*2', name: t('syntax.entries.measures.repeatBar.name'), description: t('syntax.entries.measures.repeatBar.desc') },
        { syntax: '*10', name: t('syntax.entries.measures.multiRepeat.name'), description: t('syntax.entries.measures.multiRepeat.desc') },
        {
          syntax: '{1.}  {2.}',
          name: t('syntax.entries.measures.ending.name'),
          description: t('syntax.entries.measures.ending.desc'),
          keywords: ['跳房子', '房子', '跳跃', '反复跳跃', 'ending', 'volta'],
        },
        {
          syntax: '&',
          name: t('syntax.entries.measures.voice.name'),
          description: t('syntax.entries.measures.voice.desc'),
          keywords: ['复调', '声线', '多声部', 'voice', 'polyphony', 'lane'],
        },
      ],
    },
    {
      id: 'expression',
      title: t('syntax.sections.expression.title'),
      kicker: t('syntax.sections.expression.kicker'),
      entries: [
        { syntax: '\\pppp  \\ppp  \\pp  \\p', name: t('syntax.entries.expression.ppp.name'), description: t('syntax.entries.expression.ppp.desc') },
        { syntax: '\\mp  \\mf', name: t('syntax.entries.expression.mpMf.name'), description: t('syntax.entries.expression.mpMf.desc') },
        { syntax: '\\f  \\ff  \\fff  \\ffff', name: t('syntax.entries.expression.ff.name'), description: t('syntax.entries.expression.ff.desc') },
        { syntax: '\\fp  \\sfz  \\sfp', name: t('syntax.entries.expression.fpSfz.name'), description: t('syntax.entries.expression.fpSfz.desc') },
        { syntax: '\\sf  \\fz  \\rfz', name: t('syntax.entries.expression.sfFz.name'), description: t('syntax.entries.expression.sfFz.desc') },
        {
          syntax: '^.  ^>  ^-',
          name: t('syntax.entries.expression.staccatoAccentTenuto.name'),
          description: t('syntax.entries.expression.staccatoAccentTenuto.desc'),
        },
        {
          syntax: '^r  ^f',
          name: t('syntax.entries.expression.trillFermata.name'),
          description: t('syntax.entries.expression.trillFermata.desc'),
        },
        { syntax: '^rl 1 2 ^re 3 0 |', name: t('syntax.entries.expression.longTrill.name'), description: t('syntax.entries.expression.longTrill.desc') },
        {
          syntax: '^. ^> 1',
          name: t('syntax.entries.expression.stackedMarks.name'),
          description: t('syntax.entries.expression.stackedMarks.desc'),
          keywords: ['^>^.', '组合记号', 'combined marks'],
        },
        {
          syntax: '\\mf^.1',
          name: t('syntax.entries.expression.inlineMarks.name'),
          description: t('syntax.entries.expression.inlineMarks.desc'),
          keywords: ['叠加演奏标记', '组合记号', 'stacked marks'],
        },
        {
          syntax: '^pys [1+3+5]',
          name: t('syntax.entries.expression.arpeggioDirection.name'),
          description: t('syntax.entries.expression.arpeggioDirection.desc'),
          keywords: ['^py', '^pyx', 'arpeggio'],
        },
        {
          syntax: '^q{2} 1',
          name: t('syntax.entries.expression.graceBefore.name'),
          description: t('syntax.entries.expression.graceBefore.desc'),
        },
        {
          syntax: '^q{2,#3} 1',
          name: t('syntax.entries.expression.graceBeforeGroup.name'),
          description: t('syntax.entries.expression.graceBeforeGroup.desc'),
          keywords: ['前倚音', 'leading grace notes'],
        },
        {
          syntax: "^h{2,3'} 1",
          name: t('syntax.entries.expression.graceAfter.name'),
          description: t('syntax.entries.expression.graceAfter.desc'),
        },
        {
          syntax: '^l',
          name: t('syntax.entries.expression.tremolo.name'),
          description: t('syntax.entries.expression.tremolo.desc'),
          keywords: ['颤弓', '轮指', '摇指', 'tremolo'],
        },
        {
          syntax: '^lh',
          name: t('syntax.entries.expression.slide.name'),
          description: t('syntax.entries.expression.slide.desc'),
          keywords: ['滑音', 'continuous-slide', 'slide'],
        },
        {
          syntax: '(^l)  (^.)  (^>)  (^r)  (^f)',
          name: t('syntax.entries.expression.measureLevelShorthand.name'),
          description: t('syntax.entries.expression.measureLevelShorthand.desc'),
        },
        { syntax: '// comment', name: t('syntax.entries.expression.comment.name'), description: t('syntax.entries.expression.comment.desc') },
      ],
    },
    {
      id: 'lyrics',
      title: t('syntax.sections.lyrics.title'),
      kicker: t('syntax.sections.lyrics.kicker'),
      entries: [
        {
          syntax: '/L: 一 闪 一 闪/',
          name: t('syntax.entries.lyrics.block.name'),
          description: t('syntax.entries.lyrics.block.desc'),
          keywords: ['歌词块', 'lyric', '/L:'],
        },
        {
          syntax: '一 闪 | 亮 晶',
          name: t('syntax.entries.lyrics.measure.name'),
          description: t('syntax.entries.lyrics.measure.desc'),
          keywords: ['对齐', '小节线', 'bar', 'alignment'],
        },
        {
          syntax: '一 闪 & Twinkle',
          name: t('syntax.entries.lyrics.streams.name'),
          description: t('syntax.entries.lyrics.streams.desc'),
          keywords: ['歌词流', '多段歌词', '双语', 'verse', 'stream'],
        },
        {
          syntax: 'q春 s闪 d哒 h长 w远',
          name: t('syntax.entries.lyrics.duration.name'),
          description: t('syntax.entries.lyrics.duration.desc'),
          keywords: ['歌词时值', 'duration prefix'],
        },
        {
          syntax: 'h{Twinkle} q{star}',
          name: t('syntax.entries.lyrics.braceDuration.name'),
          description: t('syntax.entries.lyrics.braceDuration.desc'),
          keywords: ['英文歌词', '花括号', 'English lyrics', 'brace'],
        },
        {
          syntax: '0 q0',
          name: t('syntax.entries.lyrics.placeholder.name'),
          description: t('syntax.entries.lyrics.placeholder.desc'),
          keywords: ['占位', '空拍', 'placeholder', 'skip'],
        },
        {
          syntax: '1/3$0$ 1/3${la}$',
          name: t('syntax.entries.lyrics.fractionalDuration.name'),
          description: t('syntax.entries.lyrics.fractionalDuration.desc'),
        },
        {
          syntax: '/L: 一 闪 |\n    亮 晶/',
          name: t('syntax.entries.lyrics.multiLine.name'),
          description: t('syntax.entries.lyrics.multiLine.desc'),
          keywords: ['多行歌词', '换行', 'multi-line'],
        },
      ],
    },
  ])

  const quickReferenceEntries = computed<SyntaxEntry[]>(() => [
    { syntax: '1–7 / 0', name: t('syntax.quickRef.scale.name'), description: t('syntax.quickRef.scale.desc') },
    { syntax: 'w0 |*8', name: t('syntax.entries.notes.multiMeasureRest.name'), description: t('syntax.entries.notes.multiMeasureRest.desc') },
    { syntax: "' / ,", name: t('syntax.quickRef.octave.name'), description: t('syntax.quickRef.octave.desc') },
    { syntax: '# / b / x / bb / n', name: t('syntax.quickRef.accidental.name'), description: t('syntax.quickRef.accidental.desc') },
    { syntax: 'qs / qf / tqs / tqf', name: t('syntax.quickRef.microtone.name'), description: t('syntax.quickRef.microtone.desc') },
    { syntax: 'w / h / q / s / d / dd', name: t('syntax.quickRef.durationPrefix.name'), description: t('syntax.quickRef.durationPrefix.desc') },
    { syntax: '. / -', name: t('syntax.quickRef.dotExtend.name'), description: t('syntax.quickRef.dotExtend.desc') },
    { syntax: '5~ / ~5', name: t('syntax.quickRef.tie.name'), description: t('syntax.quickRef.tie.desc') },
    { syntax: '( / )', name: t('syntax.quickRef.slur.name'), description: t('syntax.quickRef.slur.desc') },
    { syntax: '$...$ / *N', name: t('syntax.quickRef.groupRepeat.name'), description: t('syntax.quickRef.groupRepeat.desc') },
    { syntax: 'q$...$', name: t('syntax.quickRef.tupletDuration.name'), description: t('syntax.quickRef.tupletDuration.desc') },
    { syntax: '1/3$1$', name: t('syntax.entries.duration.fractionalEvent.name'), description: t('syntax.entries.duration.fractionalEvent.desc') },
    { syntax: '[a+b]', name: t('syntax.quickRef.chord.name'), description: t('syntax.quickRef.chord.desc') },
    { syntax: '| / || / |: :|', name: t('syntax.quickRef.barStructure.name'), description: t('syntax.quickRef.barStructure.desc') },
    { syntax: '{1.} / {2.}', name: t('syntax.quickRef.ending.name'), description: t('syntax.quickRef.ending.desc') },
    { syntax: '&', name: t('syntax.quickRef.voice.name'), description: t('syntax.quickRef.voice.desc') },
    { syntax: '\\p / \\f / \\sfz etc.', name: t('syntax.quickRef.dynamics.name'), description: t('syntax.quickRef.dynamics.desc') },
    { syntax: '^. / ^> / ^r etc.', name: t('syntax.quickRef.articulation.name'), description: t('syntax.quickRef.articulation.desc') },
    { syntax: '^q{2} ^h{3} 1', name: t('syntax.quickRef.grace.name'), description: t('syntax.quickRef.grace.desc') },
    { syntax: '^rl / ^re', name: t('syntax.entries.expression.longTrill.name'), description: t('syntax.entries.expression.longTrill.desc') },
    { syntax: '^. ^> 1', name: t('syntax.entries.expression.stackedMarks.name'), description: t('syntax.entries.expression.stackedMarks.desc') },
    { syntax: '\\mf^.1', name: t('syntax.entries.expression.inlineMarks.name'), description: t('syntax.entries.expression.inlineMarks.desc') },
    { syntax: '| {.}', name: t('syntax.entries.measures.endingClose.name'), description: t('syntax.entries.measures.endingClose.desc') },
    { syntax: '| {~.}', name: t('syntax.entries.measures.endingOpenRight.name'), description: t('syntax.entries.measures.endingOpenRight.desc') },
    { syntax: '12: / 10.', name: t('syntax.entries.measures.measureLabel.name'), description: t('syntax.entries.measures.measureLabel.desc') },
    { syntax: '^l / ^lh', name: t('syntax.quickRef.folk.name'), description: t('syntax.quickRef.folk.desc') },
    { syntax: '(^...)', name: t('syntax.quickRef.measureLevel.name'), description: t('syntax.quickRef.measureLevel.desc') },
    { syntax: 'instrument=...', name: t('syntax.quickRef.instrument.name'), description: t('syntax.quickRef.instrument.desc') },
    { syntax: '/L: .../', name: t('syntax.quickRef.lyricComment.name'), description: t('syntax.quickRef.lyricComment.desc') },
    { syntax: '1/3$0$ 1/3${la}$', name: t('syntax.entries.lyrics.fractionalDuration.name'), description: t('syntax.entries.lyrics.fractionalDuration.desc') },
    { syntax: '// @part 1 / // @page 1', name: t('syntax.quickRef.partPage.name'), description: t('syntax.quickRef.partPage.desc') },
  ])

  return { docSections, syntaxSections, quickReferenceEntries }
}
