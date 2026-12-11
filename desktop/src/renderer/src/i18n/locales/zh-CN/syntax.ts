const syntax = {
  // 侧边栏 / 页头
  eyebrow: '语法参考',
  heading: '语法说明',
  searchPlaceholder: '搜索语法、名称或说明',
  sectionNavLabel: '语法章节',
  searchAriaLabel: '搜索简谱语法',

  // 章节导航
  section: {
    quickStart: '快速开始',
    metadata: '谱面信息',
    notes: '音符与八度',
    duration: '时值与连音',
    measures: '和弦与小节',
    expression: '力度与注释',
    lyrics: '歌词',
    performanceMarks: '演奏技巧',
    quickReference: '速查表',
  },

  // 搜索结果
  search: {
    kicker: '搜索结果',
    resultCount: '找到 {count} 条相关语法',
    clear: '清除搜索',
    empty: '没有找到匹配的语法',
    backToFull: '返回完整说明',
  },

  // 代码块
  codeBlock: {
    notation: '简谱文本',
    copied: '已复制',
    copy: '复制示例',
  },

  // 表格表头
  table: {
    syntax: '语法',
    meaning: '含义',
    descOrExample: '说明或示例',
    note: '备注',
    technique: '技巧',
    notationNote: '记谱说明',
  },

  // 演奏技巧（运行时数据）
  profiles: {
    loading: '正在加载演奏技巧',
    errorTitle: '演奏技巧暂时无法加载',
    retry: '重新加载',
    empty: '当前没有可用的乐器语法',
    meta: '谱面元数据',
    noTechnique: '该模式没有专属演奏技巧',
    range: '范围写法',
    combination: '组合示例',
    techniquesSuffix: '演奏技巧',
    error: '请确认后端服务正在运行后重试。',
  },

  // 语法段落标题与副标题
  sections: {
    metadata: { title: '谱面信息', kicker: '文档设置' },
    notes: { title: '音符与八度', kicker: '音高' },
    duration: { title: '时值与连音', kicker: '节奏' },
    measures: { title: '和弦与小节', kicker: '结构' },
    expression: { title: '力度与注释', kicker: '文本与表现' },
    lyrics: { title: '歌词', kicker: '填词与对齐' },
  },

  // 快速开始搜索项
  quickStartExample: {
    groupTitle: '快速开始',
    sectionTitle: '快速开始',
    name: '快速开始示例',
    description:
      '帕赫贝尔《卡农》，包含多页（@page）、多声部（@part）、调号、拍号、速度、附点、力度与演奏法标记。',
  },

  // 语法段落条目
  entries: {
    metadata: {
      partMarker: { name: '分谱标记', desc: '独占一行。分谱编号每页从 1 连续递增，名称用双引号包裹。同页各分谱的小节跨度要一致。' },
      pageMarker: { name: '分页标记', desc: '独占一行。页码从 1 连续递增，name 可省略，小节号跨页自动连续。' },
      keySignature: { name: '调号', desc: '以 C 为大调主音。' },
      timeSignature: { name: '拍号', desc: '每小节四拍，以四分音符为一拍。' },
      midwayKeyChange: {
        name: '中途转调',
        desc: '写在小节音符之前，后续小节转为 G 调；不能写在音符之后。',
      },
      midwayMeterChange: {
        name: '中途变拍',
        desc: '写在小节音符之前，后续小节转为 3/4 拍。',
      },
      title: { name: '谱名', desc: '可选，显示在谱面顶部。' },
      instrument: {
        name: '乐器模式',
        desc: '可使用 general、erhu、ruan 或 guzheng；zhongruan 作为 ruan 的别名同样可用。',
      },
      tempo: { name: '速度', desc: '20–300 的整数 BPM；省略时按 120 播放。' },
      midwayTempo: {
        name: '中途变速',
        desc: '独占一行写在目标小节第一个音符之前，对该小节及后续小节生效。',
      },
    },
    notes: {
      scaleDegree: { name: '音级', desc: '分别表示 do 到 si。' },
      rest: { name: '休止符', desc: '占据时值但不发声。' },
      measureRest: { name: '全小节休止', desc: '按当前拍号休止一整小节，必须独占当前声线。' },
      multiMeasureRest: { name: '多小节休止', desc: '连续休止 8 个小节，谱面合画一个带数字的休止符。所有声线同时休止，不能跨调拍、速度或反复边界。' },
      octaveUp: { name: '高八度', desc: '在数字后加撇号，谱面显示上加点。' },
      octaveDown: { name: '低八度', desc: '在数字后加逗号，谱面显示下加点。' },
      accidentalSharpFlat: {
        name: '升降半音',
        desc: '在音级前写升号或降号，也可后置（如 1#、7b）。',
      },
      doubleAccidental: {
        name: '重升重降',
        desc: '分别升高或降低两个半音，可前置或后置。',
      },
      natural: { name: '还原号', desc: '取消之前的升降，只能前置。' },
      quarterAccidental: {
        name: '四分之一升/降',
        desc: '微音程，升高或降低半个半音，只能前置。',
      },
      threeQuarterAccidental: {
        name: '四分之三升/降',
        desc: '微音程，升高或降低一个半半音，只能前置。',
      },
    },
    duration: {
      whole: { name: '全音符', desc: '持续 4 拍。' },
      half: { name: '二分音符', desc: '持续 2 拍。' },
      quarter: { name: '四分音符', desc: '持续 1 拍，也是默认时值。' },
      eighth: { name: '八分音符', desc: '持续 1/2 拍。' },
      sixteenth: { name: '十六分音符', desc: '持续 1/4 拍。' },
      thirtySecond: { name: '三十二分音符', desc: '持续 1/8 拍。' },
      sixtyFourth: { name: '六十四分音符', desc: '持续 1/16 拍。' },
      shorter: {
        name: '更短时值',
        desc: '持续 1/32、1/64、1/128 拍，每多一个 d 缩短一半。',
      },
      dotted: {
        name: '附点',
        desc: '将原时值延长一半；必须写在音级之后，不能写在时值前缀与音级之间。',
      },
      fermata: { name: '延长线', desc: '每个减号延长一拍，可叠加。' },
      tie: {
        name: '延音线',
        desc: '5~ 标记起点（音符后），~5 标记终点（音符前）；跨小节时下一小节首音自动成为终点。',
      },
      triplet: { name: '三连音', desc: '紧凑写法，组内三个音总共占 1 拍。' },
      tripletSpaced: {
        name: '空格分隔连音组',
        desc: '与紧凑写法等价。',
      },
      quadruplet: { name: '四连音', desc: '组内四个音总共占 1 拍。' },
      tupletDuration: {
        name: '连音组总时值',
        desc: '组长为 2/3 拍，组内按 3:1 分配，两个音各占 1/2 和 1/6 拍。',
      },
      fractionalEvent: { name: '单音分数时值', desc: '音级 1 占三分之一拍，不显示连音数字。' },
      slur: {
        name: '连音线',
        desc: '在前一个音前写 ( 标记起点，在后一个音后写 ) 标记终点；可跨小节。',
      },
    },
    measures: {
      measureLabel: { name: '粘贴谱面的小节号', desc: '行首的 12: 或 10. 是抄录标签，解析时忽略。1. 到 7. 是附点音符。' },
      endingClose: { name: '跳房子带竖钩结束', desc: '把 {.} 紧跟在小节线后，闭合刚结束的小节，括号右端画竖钩。' },
      endingOpenRight: { name: '跳房子开口结束', desc: '把 {~.} 紧跟在小节线后，结束刚结束的小节，括号右端保留开口。' },
      chord: { name: '和弦', desc: '多个音高同时发声，并在谱面上纵向排列。' },
      chordDuration: { name: '带时值和弦', desc: '这个和弦持续 1/2 拍。' },
      barline: { name: '小节线', desc: '结束当前小节。单独一行写 | 可留空一整小节。' },
      doubleBarline: {
        name: '双小节线',
        desc: '结束当前反复组和已打开的跳房子。谱尾自动显示终止线。',
      },
      repeat: { name: '反复记号', desc: '分别表示反复段落的起点和终点。' },
      repeatBar: {
        name: '重复小节',
        desc: '当前内容重复 2 次，小节号相应增加。',
      },
      multiRepeat: { name: '多次重复', desc: '当前内容重复 10 次。' },
      ending: {
        name: '跳房子（反复跳跃房子）',
        desc:
          '{1.} 写在小节开头开始 1 房子，:| 处自动闭合并跳回反复起点；{2.} 开始 2 房子。多编号共用写作 {1,2.}；*3 可依次使用独立 {1.}/{2.}/{3.}；房子不占小节号。',
      },
      voice: {
        name: '声线分隔（复调）',
        desc:
          '复调小节内先写第 1 声线，再写 & 和第 2 声线；各声线从小节起点独立计时。例：0 1 2 3 & w1, |。',
      },
    },
    expression: {
      longTrill: { name: '长颤音', desc: '在起点音前写 ^rl，在停止音前写 ^re。^r 是单个音的短颤音。' },
      stackedMarks: { name: '叠加演奏标记', desc: '给音符 1 同时加断奏和重音。' },
      inlineMarks: { name: '力度与演奏标记连写', desc: '把中强与断奏紧贴主音 1 连写。' },
      ppp: { name: '弱力度', desc: '从极弱到弱，p 为基本弱。' },
      mpMf: { name: '中弱与中强', desc: '表示介于弱和强之间的力度。' },
      ff: { name: '强力度', desc: '从强到极强，f 为基本强。' },
      fpSfz: {
        name: '强后弱与突强',
        desc: '强后弱、突强、突强后弱。',
      },
      sfFz: { name: '强调类力度', desc: '突强、强调、加强。' },
      staccatoAccentTenuto: {
        name: '断奏、重音、保持',
        desc: '分别表示 staccato、accent、tenuto。',
      },
      trillFermata: {
        name: '颤音、延音',
        desc: '颤音 trill、延音记号 fermata。',
      },
      arpeggioDirection: { name: '琶音方向', desc: '写在和弦前。^py 无箭头，^pys 在顶端画上箭头，^pyx 在底端画下箭头。' },
      graceBefore: {
        name: '前倚音',
        desc: '在主音 1 前写 ^q{2}，让 2 作前倚音。倚音不占小节时值。',
      },
      graceBeforeGroup: {
        name: '前复倚音',
        desc: '2 和 #3 依次作主音 1 的前倚音。多个倚音用逗号分隔，可带升降号和高八度撇号。',
      },
      graceAfter: {
        name: '后倚音',
        desc: '用 ^h{...} 写在主音之前，谱面上显示在主音之后。例中 2 和高八度 3 都是主音 1 的后倚音。可与前倚音同时使用，如 ^q{2} ^h{3} 1。',
      },
      tremolo: {
        name: '颤弓/轮指/摇指',
        desc: 'tremolo（三道斜线），仅 erhu/ruan/guzheng 可用。',
      },
      slide: {
        name: '连线滑音',
        desc: '写在目标音前，连接前一个音；古筝模式自动判断上滑或下滑。',
      },
      measureLevelShorthand: {
        name: '小节级简写',
        desc: '写在小节开头，对该小节所有音符与和弦生效，休止符不继承。',
      },
      comment: { name: '注释', desc: '从双斜线开始忽略到当前行末尾。' },
    },
    lyrics: {
      block: {
        name: '歌词块',
        desc: '在简谱正文后另起一行，用 /L: 开头、/ 结尾。全谱只写一个歌词块。字或词用空格分开，每项默认占一个四分音符的时值。',
      },
      measure: {
        name: '小节对齐',
        desc: '用 | 分隔歌词小节，依次对应谱面小节。最多写到谱面的最后一小节，末尾没词的小节可省略。超出当前小节时值的词不显示。',
      },
      streams: {
        name: '多段或双语歌词',
        desc: '用 & 分隔同一小节的多行歌词，每行独立计时。各小节保留相同的行数，某一行没有词时留空，保留 &。',
      },
      duration: {
        name: '时值前缀',
        desc: 'q、s、d、h、w 分别占 1/2、1/4、1/8、2、4 个四分音符的时值。',
      },
      braceDuration: {
        name: '英文歌词时值',
        desc: '普通英文词如 star 可直接写。指定时值时，把词放进花括号，前缀写在括号外。',
      },
      placeholder: {
        name: '跳过一段时值',
        desc: '0 跳过一拍，q0 跳过半拍。它们只推进后续歌词的位置，谱面上不显示文字。',
      },
      fractionalDuration: {
        name: '分数时值',
        desc: '先跳过 1/3 拍，再让 la 占 1/3 拍。分数以四分音符时值为 1。',
      },
      multiLine: {
        name: '多行书写',
        desc: '可按小节换行，小节之间仍要写 |。块内的 /、|、& 用作语法符号，// 注释写在块外。',
      },
    },
  },

  // 速查表
  quickRef: {
    scale: { name: '音级 / 休止符', desc: '数字直接输入。' },
    octave: { name: '高 / 低八度', desc: '写在音级数字后，可叠加。' },
    accidental: {
      name: '变音',
      desc: '升、降、重升、重降、还原（可前置或后置；还原仅前缀）。',
    },
    microtone: {
      name: '微音程',
      desc: '四分之一升/降、四分之三升/降（仅前缀）。',
    },
    durationPrefix: {
      name: '时值前缀',
      desc: '全、二分、四分、八分、十六分、三十二分、六十四分音符。',
    },
    dotExtend: {
      name: '附点 / 延长线',
      desc: '附点延长一半（写在音级后），- 每个延长一拍。',
    },
    tie: {
      name: '延音线',
      desc: '起点（音符后）/ 终点（音符前），跨小节自动传播。',
    },
    slur: { name: '连音线', desc: '前缀 ( 标记起点，后缀 ) 标记终点。' },
    groupRepeat: {
      name: '连音组 / 重复',
      desc: '$ 包裹连音组（紧凑或空格分隔），*N 重复当前小节 N 次。',
    },
    tupletDuration: { name: '连音组总时值', desc: '前缀指定组长，组内写法决定相对长短。' },
    chord: { name: '和弦', desc: '方括号内 + 分隔，可加时值前缀。' },
    barStructure: {
      name: '小节结构',
      desc: '小节线、双小节线、反复记号。',
    },
    ending: {
      name: '跳房子',
      desc: '{1.} 开房子，:| 或下一个 {N.} 自动闭合；编号决定第几遍演奏。',
    },
    voice: {
      name: '声线分隔',
      desc: '复调小节内分隔并行旋律线；每条声线从小节起点独立计时。',
    },
    dynamics: { name: '力度', desc: '16 种力度标记，\\ 加符号。' },
    articulation: {
      name: '演奏法',
      desc: '断奏、重音、颤音等，^ 加标记。',
    },
    grace: {
      name: '前倚音 / 后倚音',
      desc: '两种标记都写在主音前，允许同一主音同时拥有前后倚音；同侧多个倚音用逗号分隔。连音组内写 $1 ^q{2} ^h{3} 4 5$（用空格分隔）。',
    },
    folk: {
      name: '民乐标记',
      desc: '颤弓/轮指/摇指（^l）、连线滑音（^lh），仅 erhu/ruan/guzheng。',
    },
    measureLevel: {
      name: '小节级标记',
      desc: '括号包裹，写在小节开头。',
    },
    instrument: {
      name: '乐器模式',
      desc: '普通、二胡、阮或古筝（zhongruan 同 ruan）。',
    },
    lyricComment: {
      name: '歌词 / 注释',
      desc: '歌词块 /L: .../ 按小节对齐；| 划分歌词小节，& 分隔歌词流，可跨行书写。',
    },
    partPage: {
      name: '分谱 / 分页',
      desc: '多声部或多页输入标记。',
    },
  },

  preview: {
    unavailable: '暂无预览图片',
    alt: '{name}渲染示例',
  },

  // 提示消息
  message: {
    exampleCopied: '示例已复制',
    copyFailed: '复制失败，请稍后重试',
  },
}

export default syntax
