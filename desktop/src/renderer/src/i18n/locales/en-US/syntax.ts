import type zhSyntax from '../zh-CN/syntax'

const syntax: typeof zhSyntax = {
  // Sidebar / page header
  eyebrow: 'Syntax Reference',
  heading: 'Syntax Guide',
  searchPlaceholder: 'Search syntax, names, or descriptions',
  sectionNavLabel: 'Syntax sections',
  searchAriaLabel: 'Search numbered-notation syntax',

  // Section navigation
  section: {
    quickStart: 'Quick Start',
    metadata: 'Score Metadata',
    notes: 'Notes & Octaves',
    duration: 'Durations & Tuplets',
    measures: 'Chords & Measures',
    expression: 'Dynamics & Annotations',
    lyrics: 'Lyrics',
    performanceMarks: 'Performance Techniques',
    quickReference: 'Quick Reference',
  },

  // Search results
  search: {
    kicker: 'Search Results',
    resultCount: 'Found {count} matching syntax entries',
    clear: 'Clear search',
    empty: 'No matching syntax found',
    backToFull: 'Back to full guide',
  },

  // Code block
  codeBlock: {
    notation: 'Numbered Notation',
    copied: 'Copied',
    copy: 'Copy example',
  },

  // Table headers
  table: {
    syntax: 'Syntax',
    meaning: 'Meaning',
    descOrExample: 'Notes or Example',
    note: 'Remarks',
    technique: 'Technique',
    notationNote: 'Notation Notes',
  },

  // Performance techniques (runtime data)
  profiles: {
    loading: 'Loading performance techniques',
    errorTitle: 'Performance techniques unavailable',
    retry: 'Reload',
    empty: 'No instrument syntax available',
    meta: 'Score Metadata',
    noTechnique: 'No exclusive techniques for this mode',
    range: 'Range Notation',
    combination: 'Combination Examples',
    techniquesSuffix: ' Techniques',
    error: 'Please confirm the backend service is running and try again.',
  },

  // Syntax section titles and kickers
  sections: {
    metadata: { title: 'Score Metadata', kicker: 'Document Settings' },
    notes: { title: 'Notes & Octaves', kicker: 'Pitch' },
    duration: { title: 'Durations & Tuplets', kicker: 'Rhythm' },
    measures: { title: 'Chords & Measures', kicker: 'Structure' },
    expression: {
      title: 'Dynamics & Annotations',
      kicker: 'Text & Expression',
    },
    lyrics: { title: 'Lyrics', kicker: 'Lyrics & Alignment' },
  },

  // Quick start search item
  quickStartExample: {
    groupTitle: 'Quick Start',
    sectionTitle: 'Quick Start',
    name: 'Quick Start Example',
    description:
      "Pachelbel's Canon, with multiple pages (@page), voices (@part), key signature, time signature, tempo, dotted notes, dynamics, and articulation marks.",
  },

  // Syntax section entries
  entries: {
    metadata: {
      partMarker: { name: 'Part marker', desc: 'Use its own line. Number parts consecutively from 1 on each page and quote the name. Parts on the same page must span the same number of measures.' },
      pageMarker: { name: 'Page marker', desc: 'Use its own line. Number pages consecutively from 1. The name is optional and measure numbers continue across pages.' },
      keySignature: { name: 'Key Signature', desc: 'Uses C as the tonal center.' },
      timeSignature: {
        name: 'Time Signature',
        desc: 'Four beats per measure, quarter note gets one beat.',
      },
      midwayKeyChange: {
        name: 'Mid-score Key Change',
        desc: 'Written before a measure’s notes; subsequent measures switch to G. Cannot be written after notes.',
      },
      midwayMeterChange: {
        name: 'Mid-score Meter Change',
        desc: 'Written before a measure’s notes; subsequent measures switch to 3/4.',
      },
      title: { name: 'Score Title', desc: 'Optional, shown at the top of the score.' },
      instrument: {
        name: 'Instrument Mode',
        desc: 'Use general, erhu, ruan, or guzheng; zhongruan is also accepted as an alias of ruan.',
      },
      tempo: {
        name: 'Tempo',
        desc: 'An integer BPM from 20–300; defaults to 120 when omitted.',
      },
      midwayTempo: {
        name: 'Mid-score Tempo Change',
        desc: 'On its own line before the first note of the target measure, applying to that measure and those after.',
      },
    },
    notes: {
      scaleDegree: { name: 'Scale Degrees', desc: 'Represent do through si.' },
      rest: { name: 'Rest', desc: 'Holds duration but produces no sound.' },
      measureRest: { name: 'Full-measure rest', desc: 'Rests for a full measure at the current meter and stands alone in its voice.' },
      multiMeasureRest: { name: 'Multi-measure rest', desc: 'Rests for eight full measures and draws one numbered rest. All voices rest together. Stops at key, meter, tempo or repeat boundaries.' },
      octaveUp: {
        name: 'Octave Up',
        desc: 'Add an apostrophe after the digit; displayed with an over-dot.',
      },
      octaveDown: {
        name: 'Octave Down',
        desc: 'Add a comma after the digit; displayed with an under-dot.',
      },
      accidentalSharpFlat: {
        name: 'Sharp / Flat',
        desc: 'Write a sharp or flat before the degree, or after (e.g. 1#, 7b).',
      },
      doubleAccidental: {
        name: 'Double Sharp / Flat',
        desc: 'Raise or lower by two semitones; may be prefixed or suffixed.',
      },
      natural: {
        name: 'Natural',
        desc: 'Cancels a previous accidental; prefix only.',
      },
      quarterAccidental: {
        name: 'Quarter Sharp / Flat',
        desc: 'Microtone, raise or lower by half a semitone; prefix only.',
      },
      threeQuarterAccidental: {
        name: 'Three-quarter Sharp / Flat',
        desc: 'Microtone, raise or lower by one and a half semitones; prefix only.',
      },
    },
    duration: {
      whole: { name: 'Whole Note', desc: 'Lasts 4 beats.' },
      half: { name: 'Half Note', desc: 'Lasts 2 beats.' },
      quarter: { name: 'Quarter Note', desc: 'Lasts 1 beat; also the default.' },
      eighth: { name: 'Eighth Note', desc: 'Lasts 1/2 beat.' },
      sixteenth: { name: 'Sixteenth Note', desc: 'Lasts 1/4 beat.' },
      thirtySecond: { name: 'Thirty-second Note', desc: 'Lasts 1/8 beat.' },
      sixtyFourth: { name: 'Sixty-fourth Note', desc: 'Lasts 1/16 beat.' },
      shorter: {
        name: 'Shorter Durations',
        desc: 'Last 1/32, 1/64, 1/128 beat; each extra d halves the duration.',
      },
      dotted: {
        name: 'Dotted',
        desc: 'Extends the duration by half; must follow the degree, never between a duration prefix and the degree.',
      },
      fermata: {
        name: 'Extension Line',
        desc: 'Each dash adds one beat; may be stacked.',
      },
      tie: {
        name: 'Tie',
        desc: '5~ marks the start (after a note), ~5 marks the end (before a note); across a barline the next measure’s first note becomes the end automatically.',
      },
      triplet: {
        name: 'Triplet',
        desc: 'Compact form; the three notes in the group share 1 beat.',
      },
      tripletSpaced: {
        name: 'Space-separated Tuplet',
        desc: 'Equivalent to the compact form.',
      },
      quadruplet: {
        name: 'Quadruplet',
        desc: 'The four notes in the group share 1 beat.',
      },
      tupletDuration: {
        name: 'Tuplet Duration',
        desc: 'The group lasts 2/3 of a beat. The 3:1 weights give the notes 1/2 and 1/6 of a beat.',
      },
      fractionalEvent: { name: 'Fractional Note Duration', desc: 'Degree 1 lasts one third of a beat. No tuplet number is shown.' },
      slur: {
        name: 'Slur',
        desc: 'Write ( before the previous note for the start and ) after the next note for the end; may cross barlines.',
      },
    },
    measures: {
      measureLabel: { name: 'Copied measure label', desc: 'Leading labels such as 12: or 10. are ignored. The tokens 1. through 7. are dotted notes.' },
      endingClose: { name: 'Close a repeat ending with a hook', desc: 'Place {.} immediately after the barline. It closes the ending at the previous measure and draws a right hook.' },
      endingOpenRight: { name: 'End a repeat ending without a hook', desc: 'Place {~.} immediately after the barline. It ends the bracket at the previous measure with an open right edge.' },
      chord: {
        name: 'Chord',
        desc: 'Multiple pitches sound together, stacked vertically on the staff.',
      },
      chordDuration: {
        name: 'Chord with Duration',
        desc: 'This chord lasts 1/2 beat.',
      },
      barline: { name: 'Barline', desc: 'Ends the current measure. A | on its own line leaves a full measure blank.' },
      doubleBarline: {
        name: 'Double Barline',
        desc: 'Ends the current repeat group and closes an open repeat ending. The final measure automatically shows an end barline.',
      },
      repeat: {
        name: 'Repeat Marks',
        desc: 'Mark the start and end of a repeated passage, respectively.',
      },
      repeatBar: {
        name: 'Repeat Measure',
        desc: 'Repeats the current content 2 times; measure numbers increase accordingly.',
      },
      multiRepeat: { name: 'Multiple Repeats', desc: 'Repeats the current content 10 times.' },
      ending: {
        name: 'Volta Endings (1st/2nd House)',
        desc:
          '{1.} at the start of a measure opens the 1st ending; :| closes it and jumps back to the repeat start; {2.} opens the 2nd ending. Shared endings use {1,2.}; *3 also supports independent {1.}/{2.}/{3.}; houses do not consume measure numbers.',
      },
      voice: {
        name: 'Voice Separator (Polyphony)',
        desc:
          'In a polyphonic measure, write voice 1 first, then & and voice 2; each voice is timed independently from the measure start. Example: 0 1 2 3 & w1, |.',
      },
    },
    expression: {
      longTrill: { name: 'Long trill', desc: 'Write ^rl before the starting note and ^re before the stopping note. ^r is a short trill on a single note.' },
      stackedMarks: { name: 'Stacked marks', desc: 'Add both staccato and an accent to note 1.' },
      inlineMarks: { name: 'Inline dynamics and articulation', desc: 'Attach mezzo-forte and staccato directly to note 1.' },
      ppp: {
        name: 'Soft Dynamics',
        desc: 'From very soft to soft; p is the base soft mark.',
      },
      mpMf: {
        name: 'Mezzo Soft / Mezzo Forte',
        desc: 'Dynamics between soft and loud.',
      },
      ff: {
        name: 'Loud Dynamics',
        desc: 'From loud to very loud; f is the base loud mark.',
      },
      fpSfz: {
        name: 'Forte-piano & Sforzando',
        desc: 'Forte-piano, sforzando, sforzando-piano.',
      },
      sfFz: {
        name: 'Emphasis Dynamics',
        desc: 'Sforzato, emphasis, reinforced.',
      },
      staccatoAccentTenuto: {
        name: 'Staccato, Accent, Tenuto',
        desc: 'Represent staccato, accent, and tenuto, respectively.',
      },
      trillFermata: {
        name: 'Trill, Fermata',
        desc: 'Trill and fermata mark.',
      },
      arpeggioDirection: { name: 'Arpeggio direction', desc: 'Place before the chord. ^py has no arrow, ^pys has an up arrow at the top, and ^pyx has a down arrow at the bottom.' },
      graceBefore: {
        name: 'Leading Grace Note',
        desc: 'Write ^q{2} before the main note 1 to add a leading grace note. Grace notes do not use any of the measure duration.',
      },
      graceBeforeGroup: {
        name: 'Leading Grace Note Group',
        desc: 'Play 2 and #3 before the main note 1. Separate grace notes with commas. Accidentals and apostrophes for higher octaves are supported.',
      },
      graceAfter: {
        name: 'Trailing Grace Notes',
        desc: 'Write ^h{...} before the main note. The score shows the grace notes after it. In this example, 2 and upper-octave 3 follow the main note 1. Both groups may coexist, e.g. ^q{2} ^h{3} 1.',
      },
      tremolo: {
        name: 'Tremolo / Roll / Shake',
        desc: 'Tremolo (three slashes); available only for erhu/ruan/guzheng.',
      },
      slide: {
        name: 'Connected Glissando',
        desc: 'Written before the target note, connecting to the previous note; guzheng mode auto-decides up or down.',
      },
      measureLevelShorthand: {
        name: 'Measure-level Shorthand',
        desc: 'Written at the start of a measure, applying to all notes and chords in it; rests do not inherit it.',
      },
      comment: {
        name: 'Comment',
        desc: 'Ignored from the double slash to the end of the current line.',
      },
    },
    lyrics: {
      block: {
        name: 'Lyric Block',
        desc: 'Start a new line after the score body with /L: and close it with /. Use one block per score. Separate words or syllables with spaces. Each takes one quarter note by default.',
      },
      measure: {
        name: 'Measure Alignment',
        desc: 'Separate lyric measures with | to match the score in order. Stop at or before the last measure of the score. You can omit trailing measures with no lyrics. Words that exceed the measure duration are hidden.',
      },
      streams: {
        name: 'Verses or Translations',
        desc: 'Separate lyric lines within a measure with &. Each line has its own timing. Keep the same number of lines in each measure, leaving empty slots and keeping their separators.',
      },
      duration: {
        name: 'Duration Prefixes',
        desc: 'The prefixes q, s, d, h, and w take 1/2, 1/4, 1/8, 2, and 4 quarter notes respectively.',
      },
      braceDuration: {
        name: 'Timing English Lyrics',
        desc: 'Write ordinary words such as star directly. To set a word’s duration, wrap it in braces and put the prefix outside.',
      },
      placeholder: {
        name: 'Silent Placeholder',
        desc: 'Use 0 to skip one quarter note or q0 to skip half a quarter note. Placeholders advance the lyrics without printing text.',
      },
      fractionalDuration: {
        name: 'Fractional Duration',
        desc: 'Skip one third of a quarter note, then let la take another third. A fraction of 1 equals one quarter note.',
      },
      multiLine: {
        name: 'Line Breaks',
        desc: 'You can start each measure on a new line and still separate measures with |. The symbols /, |, and & are reserved inside the block. Put // comments outside it.',
      },
    },
  },

  // Quick reference
  quickRef: {
    scale: { name: 'Degrees / Rest', desc: 'Type the digits directly.' },
    octave: {
      name: 'Octave Up / Down',
      desc: 'Written after the degree digit; may be stacked.',
    },
    accidental: {
      name: 'Accidentals',
      desc: 'Sharp, flat, double sharp, double flat, natural (prefix or suffix; natural prefix only).',
    },
    microtone: {
      name: 'Microtones',
      desc: 'Quarter sharp/flat, three-quarter sharp/flat (prefix only).',
    },
    durationPrefix: {
      name: 'Duration Prefixes',
      desc: 'Whole, half, quarter, eighth, sixteenth, thirty-second, sixty-fourth notes.',
    },
    dotExtend: {
      name: 'Dot / Extension',
      desc: 'Dot extends by half (after degree); - adds one beat each.',
    },
    tie: {
      name: 'Tie',
      desc: 'Start (after note) / end (before note); propagates across barlines automatically.',
    },
    slur: { name: 'Slur', desc: 'Prefix ( marks start, suffix ) marks end.' },
    groupRepeat: {
      name: 'Tuplet / Repeat',
      desc: '$ wraps a tuplet group (compact or space-separated); *N repeats the current measure N times.',
    },
    tupletDuration: {
      name: 'Tuplet Duration',
      desc: 'The prefix sets the total duration. The notes carry relative weights.',
    },
    chord: {
      name: 'Chord',
      desc: 'Inside brackets, + separated, duration prefix allowed.',
    },
    barStructure: {
      name: 'Bar Structure',
      desc: 'Barline, double barline, repeat marks.',
    },
    ending: {
      name: 'Volta Endings',
      desc: '{1.} opens a house; :| or the next {N.} closes it; the number selects the pass it plays on.',
    },
    voice: {
      name: 'Voice Separator',
      desc: 'Separates parallel melodic lines in a polyphonic measure; each voice is timed from the measure start.',
    },
    dynamics: {
      name: 'Dynamics',
      desc: '16 dynamic marks, \\ followed by the symbol.',
    },
    articulation: {
      name: 'Articulation',
      desc: 'Staccato, accent, trill, etc., ^ followed by the mark.',
    },
    grace: {
      name: 'Leading / Trailing Grace Notes',
      desc: 'Write both marks before the main note. A principal note can have one leading and one trailing group together; separate pitches on the same side with commas. Inside a tuplet, use $1 ^q{2} ^h{3} 4 5$ with spaces.',
    },
    folk: {
      name: 'Folk Marks',
      desc: 'Tremolo/roll/shake (^l), connected glissando (^lh); erhu/ruan/guzheng only.',
    },
    measureLevel: {
      name: 'Measure-level Mark',
      desc: 'Wrapped in parentheses, written at the measure start.',
    },
    instrument: {
      name: 'Instrument Mode',
      desc: 'General, erhu, ruan, or guzheng (zhongruan same as ruan).',
    },
    lyricComment: {
      name: 'Lyric / Comment',
      desc: 'The /L: .../ lyric block aligns by measure; | separates lyric measures, & separates lyric streams, and the block may span multiple lines.',
    },
    partPage: {
      name: 'Part / Page',
      desc: 'Multi-voice or multi-page input markers.',
    },
  },

  preview: {
    unavailable: 'No preview available',
    alt: 'Rendered example: {name}',
  },

  // Toast messages
  message: {
    exampleCopied: 'Example copied',
    copyFailed: 'Copy failed, please try again',
  },
}

export default syntax
