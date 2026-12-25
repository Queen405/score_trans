import { expressionSyntax } from './expressionSyntax'
import type { EntryId } from '../../../views/syntax/catalog'
import type zhSyntax from '../zh-CN/syntax'

// Each entry contains its name, one-line summary and illustrated explanation.
const entries: Record<EntryId, [string, string, string]> = {
  keySignature: [
    "Key signature",
    "Set the pitch of scale degree 1.",
    "Write 「1=C」 at the start of the score. In this key, 「1」 represents C and 「5」 represents G. For B-flat, use 「1=Bb」.",
  ],
  timeSignature: [
    "Time signature",
    "Set the number of beats per measure and the beat unit.",
    "The top number gives the count per measure. The bottom number identifies the note value to count. In 「4/4」, each measure holds four quarter notes.",
  ],
  keyChange: [
    "Key change",
    "Change the key at a measure boundary.",
    "Place the new key before the first note of the measure. In the second measure, 「1=G」 changes the pitch of 「1」 to G. The setting applies until the next key change.",
  ],
  meterChange: [
    "Meter change",
    "Change the meter at a measure boundary.",
    "Enter the new time signature before the first note. The example changes from 「4/4」 to 「3/4」, so the second measure holds three quarter notes.",
  ],
  title: [
    "Score title",
    "Display a title above the music.",
    "Put 「title=」 and the title on a separate line before the music. A title may contain spaces. No quotation marks are needed.",
  ],
  instrument: [
    "Instrument mode",
    "Choose an instrument and its available markings.",
    "Use 「instrument=erhu」 before the music to enable erhu bowing and fingering marks. Other modes are 「general」, 「ruan」 and 「guzheng」. The value 「zhongruan」 also selects ruan mode.",
  ],
  tempo: [
    "Initial tempo",
    "Set the starting tempo in beats per minute.",
    "Put 「tempo=120」 on its own line before the music for 120 beats per minute. Use an integer from 20 to 300. The default is 120 BPM.",
  ],
  tempoChange: [
    "Tempo change",
    "Change the tempo at the start of a measure.",
    "Put the new tempo on its own line before the measure. Playback starts at 120 BPM and changes to 80 BPM at the second measure.",
  ],
  part: [
    "Part marker",
    "Identify a part by number and name.",
    "Start each part with a separate 「// @part」 line. Follow it with a number and a name in double quotes. Start numbering at 1 on each page. All parts on a page must span the same number of measures. Add group=2 after the name. Spaces around the equals sign are optional. Use the same group number for each member. A declaration on any page applies to that part throughout the score. Positive group numbers increase and may skip values. Keep members together. Use group=0 for an independent part. Without a declaration, adjacent matching names group automatically, except for the default name Voice. On pages with the maximum part count and consistent names and staves, Voice inherits the name and group of the same part number on other full pages. When only some identically named instruments appear on a page, repeat their group numbers there. Keep the same order within each group across pages.",
  ],
  page: [
    "Page marker",
    "Mark a source page without restarting measure numbers.",
    "Put 「// @page」 on a separate line before the music for each page. Number pages consecutively from 1. The file name is optional. Blank and header-only pages may omit part markers. Parts without measures are skipped. Written rests remain. In multipart scores, pages with music require // @part.",
  ],
  degrees: [
    "Scale degrees",
    "The digits 1 to 7 represent the seven scale degrees.",
    "Separate notes with spaces. In 「1=C」, the digits 「1 2 3 4 5 6 7」 correspond to C, D, E, F, G, A and B. The final 「1'」 is one octave above the first 「1」.",
  ],
  rest: [
    "Rest",
    "Use 0 for a rest with the same duration rules as a note.",
    "A plain 「0」 is a quarter rest. Use 「q0」 for an eighth rest. In the first measure, beats two and four are silent.",
  ],
  measureRest: [
    "Whole-measure rest",
    "Rest for one complete measure in the current meter.",
    "Use 「w0」 by itself in a voice. It lasts three beats in 3/4 and four beats in 4/4. No other notes can occur in that voice in the same measure.",
  ],
  multirest: [
    "Multimeasure rest",
    "Show consecutive silent measures as one rest.",
    "In 「w0 |*8」, the number 8 counts all silent measures. Keep 「|*」 together and use a count from 2 to 1000. All voices must rest together. The span cannot contain lyrics or cross a repeat, key, meter or tempo change.",
  ],
  octaveUp: [
    "Octave up",
    "Each apostrophe raises the pitch by one octave.",
    "Place an apostrophe directly after the digit. 「1'」 sounds one octave above 「1」 and has one dot above it. Two apostrophes in 「1''」 raise it two octaves.",
  ],
  octaveDown: [
    "Octave down",
    "Each comma lowers the pitch by one octave.",
    "Place a comma directly after the digit. 「1,」 sounds one octave below 「1」 and has one dot below it. Two commas in 「1,,」 lower it two octaves.",
  ],
  accidental: [
    "Sharp and flat",
    "Raise or lower a pitch by one semitone.",
    "Use 「#」 to raise a note by a semitone or 「b」 to lower it. Either sign can precede or follow the digit. For example, 「#1」 and 「1#」 give the same pitch.",
  ],
  doubleAccidental: [
    "Double sharp and flat",
    "Raise or lower a pitch by two semitones.",
    "「x4」 raises scale degree 4 by two semitones. 「bb7」 lowers scale degree 7 by two semitones. Both signs may also follow the digit.",
  ],
  natural: [
    "Natural",
    "Restore the pitch of an unaltered scale degree.",
    "Place 「n」 or 「♮」 before the digit. After 「#4」 in this example, 「n4」 marks the return to the unaltered fourth degree. The natural sign must precede the digit.",
  ],
  quarterTone: [
    "Quarter tone",
    "Raise or lower a note by half a semitone.",
    "Use 「qs」 for a quarter sharp and 「qf」 for a quarter flat. In 「qs1」, the two letters form a single accidental before the digit.",
  ],
  threeQuarterTone: [
    "Three-quarter tone",
    "Raise or lower a note by one and a half semitones.",
    "Place 「tqs」 before a digit to raise the pitch by three quarters of a whole tone. Use 「tqf」 to lower it by the same interval.",
  ],
  whole: [
    "Whole note",
    "Lasts four beats in 4/4.",
    "Prefix the digit with 「w」. In this 4/4 example, 「w1」 and 「w5」 each fill one measure. Three dashes follow each digit.",
  ],
  half: [
    "Half note",
    "Lasts two beats in 4/4.",
    "Add 「h」 before the digit. A half note lasts as long as two quarter notes. One dash follows the digit in the score.",
  ],
  quarter: [
    "Quarter note",
    "A digit alone represents a quarter note.",
    "Enter the digit on its own. Each of the four notes in the first measure lasts one beat in 4/4. Rests use the same default duration.",
  ],
  eighth: [
    "Eighth note",
    "Half a beat in 4/4, with one line below the digit.",
    "Write 「q」 before the digit. The first two notes, 「q1 q2」, share one beat equally in 4/4.",
  ],
  sixteenth: [
    "Sixteenth note",
    "One quarter of a beat in 4/4, with two lines below.",
    "Use the prefix 「s」. The four notes in 「s1 s2 s3 s5」 fill one beat in 4/4.",
  ],
  thirtySecond: [
    "32nd note",
    "One eighth of a beat in 4/4, with three lines below.",
    "Use the prefix 「d」. The two notes in 「d1 d2」 together last as long as one sixteenth note.",
  ],
  sixtyFourth: [
    "64th note",
    "One sixteenth of a beat in 4/4, with four lines below.",
    "Use the prefix 「dd」. The two notes in 「dd1 dd2」 together last as long as one 32nd note.",
  ],
  shorter: [
    "Shorter values",
    "Each additional d halves the duration.",
    "In quarter-note units, 「ddd1」 lasts 1/32, 「dddd1」 lasts 1/64 and 「ddddd1」 lasts 1/128.",
  ],
  dot: [
    "Augmentation dot",
    "Add half of the original duration.",
    "Place the dot after the digit. In 4/4, 「5.」 lasts one and a half beats. The following 「q3」 adds half a beat, bringing the total to two.",
  ],
  dash: [
    "Duration dash",
    "Each dash adds the value of one quarter note.",
    "Append 「-」 to the note. When a quarter note gets one beat, 「1-」 lasts two beats and 「1--」 lasts three.",
  ],
  tie: [
    "Tie",
    "Sustain one pitch across adjacent notes.",
    "Put 「~」 after the first note and before the next note of the same pitch. In 「5~ | ~5」, play 5 once and hold it for two beats across the barline.",
  ],
  triplet: [
    "Triplet",
    "Fit three equal notes into one quarter note.",
    "Enclose three digits in 「$」 signs. With no prefix, the group lasts one quarter note. In this 4/4 example, each note in 「$123$」 lasts one third of a beat.",
  ],
  spacedTuplet: [
    "Spaced tuplets",
    "Use spaces to separate marked notes in a tuplet.",
    "「$1 2 3$」 has the same timing as 「$123$」. Use spaces to make accidentals, chords and performance marks easier to associate with the correct note.",
  ],
  quadruplet: [
    "Quadruplet",
    "Fit four equal notes into one quarter note.",
    "Enclose four notes in one pair of 「$」 signs. In 「$1235$」, each note takes a quarter of the beat.",
  ],
  tupletDuration: [
    "Tuplet duration",
    "The prefix sets the total. Note values set the proportions.",
    "The prefix in 「2/3$q1. s2$」 gives the group two thirds of a quarter note. A dotted eighth and a sixteenth divide that time in a ratio of 3 to 1. The notes last 1/2 and 1/6 of a beat in 4/4.",
  ],
  fraction: [
    "Fractional duration",
    "Give one note or rest an exact fraction of a quarter note.",
    "Put the fraction before the first 「$」 and enclose a single note or rest. 「1/3$1$」 lasts one third of a quarter note. No tuplet number appears.",
  ],
  slur: [
    "Slur",
    "Mark a group of notes to play smoothly.",
    "Write 「(」 before the first note and 「)」 after the last. In the first measure, play smoothly from 1 to 5 without changing the note values. Slurs can cross barlines. Nested slurs are unsupported.",
  ],
  chord: [
    "Chord",
    "Join pitches that sound together with a plus sign.",
    "Enclose the digits in square brackets and separate them with 「+」. In 「[1+3+5]」, the three notes sound together. The highest note appears at the top.",
  ],
  chordDuration: [
    "Chord duration",
    "Place the duration prefix before the opening bracket.",
    "In 「q[1+3+5]」, the prefix 「q」 gives all three pitches the duration of one eighth note.",
  ],
  chordSymbol: [
    "Chord symbol label",
    "Show letter chord names such as C or Am7 above the melody.",
    "Start a new line with /C: and close it with a standalone slash. Use | for physical measures and & for lanes, with the same lane count in every measure. {C} advances one beat, h{C} advances two beats, and 0 or q0 advances without drawing. A slash inside C/G does not close the block. Inside {braces} a label may contain spaces and & (no nested braces), whereas bare labels cannot contain whitespace or &. Labels sit above the staff without sounding or consuming melody beats, unlike [1+3+5].",
  ],
  barline: [
    "Barline",
    "End the current measure.",
    "Place 「|」 after the last note of a measure. To leave a full measure empty, put 「|」 on a line of its own.",
  ],
  doubleBarline: [
    "Double barline",
    "End a section and close any active repeat or ending.",
    "Use 「||」 at the end of a section. At the end of the score, the final barline consists of a thin line and a thick line.",
  ],
  measureLabel: [
    "Measure labels",
    "Keep measure numbers when pasting a score.",
    "A leading 「12:」 or 「10.」 is a label. The digits 1 to 7 followed by a dot are dotted notes. To label the first measure, use 「1:」.",
  ],
  closedEnding: [
    "Closed ending",
    "End the bracket with a vertical hook.",
    "Place 「{.}」 immediately after the barline. The ending bracket stops at that barline with a downward hook.",
  ],
  openEnding: [
    "Open ending",
    "End the bracket without a vertical hook.",
    "Place 「{~.}」 immediately after the barline. The bracket ends there with its right edge open.",
  ],
  repeat: [
    "Repeat signs",
    "Mark the beginning and end of a repeated passage.",
    "Put 「|:」 before the passage and 「:|」 after it. On the first pass, return to the opening sign and play the passage again.",
  ],
  repeatMeasure: [
    "Single-measure repeat",
    "Set the number of passes before the end repeat sign.",
    "Enclose one measure between 「|:」 and 「:|」. Put 「*2」 before 「:|」 to play it twice in total, including the first pass.",
  ],
  repeatCount: [
    "Repeat count",
    "An asterisk and a number set the total number of passes.",
    "Place 「*10」 before 「:|」 to play the passage ten times in total. Keep the digits together immediately after the asterisk.",
  ],
  endings: [
    "Alternate endings",
    "Choose a different ending on each pass.",
    "Place the ending number before its first note. Play 「{1.}」 on the first pass and return at 「:|」. On the second pass, skip the first ending and play 「{2.}」. Use 「{1,2.}」 for a shared ending.",
  ],
  voices: [
    "Multiple voices",
    "Separate simultaneous voices in a measure with &.",
    "Each voice starts at the beginning of the measure. The first voice rests for one beat before playing 「1 2 3」. The second voice holds 「w1,」 for all four beats.",
  ],
  ...expressionSyntax,
  articulation: [
    "Articulation",
    "Mark a note as short, accented or sustained.",
    "Use 「^.」 for staccato, 「^>」 for an accent and 「^-」 for tenuto. The example applies these markings to 1, 2 and 3 respectively.",
  ],
  trillFermata: [
    "Trill and fermata",
    "Add a trill or a pause on one note.",
    "Use 「^r」 for a short trill above one note. A fermata, 「^f」, lets the performer hold the note longer without specifying a number of extra beats.",
  ],
  longTrill: [
    "Extended trill",
    "Mark the start and end of a trill across notes.",
    "Put 「^rl」 before the first note and 「^re」 before the note where the trill stops. Here the trill begins on 1 and stops at 3.",
  ],
  stacked: [
    "Combined markings",
    "Apply several markings to one note.",
    "List the markings before the same note. 「^. ^> 1」 gives scale degree 1 both a staccato mark and an accent without changing its written duration.",
  ],
  compact: [
    "Compact markings",
    "Write dynamics and articulation together before a note.",
    "In 「\\mf^.1」, 「\\mf」 sets the dynamic, 「^.」 marks staccato and 「1」 gives the pitch. You can also write 「\\mf ^. 1」.",
  ],
  arpeggios: [
    "Arpeggio direction",
    "Set the order in which chord tones sound.",
    "Place 「^py」 before a chord for an arpeggio without a direction arrow. Use 「^pys」 for low to high or 「^pyx」 for high to low.",
  ],
  graceBefore: [
    "Grace note before a note",
    "Play a grace note before the main note.",
    "Write 「^q{2}」 before the main note. The small 2 appears above and to the left of 1. It adds no time to the measure.",
  ],
  graceGroup: [
    "Grace-note group",
    "Play several grace notes before the main note.",
    "Separate the grace notes with commas inside one pair of braces. In 「^q{2,#3} 1」, play 2 and raised 3 before the main note 1. For either grace group, a trailing comma lowers the pitch by one octave. In ^q{1,,2}, the first comma lowers 1 and the second separates it from 2. Write ^h{5,,} for 5 two octaves down.",
  ],
  graceAfter: [
    "Grace notes after a note",
    "Play grace notes after the main note.",
    "Write 「^h{2,3'}」 before the main note. The score places 2 and the higher 3 to its right. One main note can have grace notes on both sides.",
  ],
  tremolo: [
    "Tremolo",
    "The instrument determines the tremolo technique.",
    "Put 「^l」 before the note. The three strokes indicate bow tremolo on erhu, repeated picking on ruan or thumb tremolo on guzheng.",
  ],
  slide: [
    "Connecting slide",
    "Slide from the preceding note to the marked note.",
    "Place 「^lh」 before the destination note. In 「3 ^lh 5」, slide from 3 to 5. This marking is available for erhu, ruan and guzheng.",
  ],
  measureMark: [
    "Measure-wide markings",
    "Apply one marking throughout a measure.",
    "Enclose the mark in parentheses at the start of the measure. 「(^.)」 marks every note and chord in that measure as staccato. Rests are unaffected.",
  ],
  comment: [
    "Line comment",
    "Add a comment that does not appear in the score.",
    "Use 「//」 outside the lyrics block to comment out the rest of a line. The part and page directives 「// @part」 and 「// @page」 each go on a separate line.",
  ],
  lyricsBlock: [
    "Lyrics block",
    "Place all lyrics after the music.",
    "Start a new line with 「/L:」 and end the block with 「/」. Use one block per score. Separate syllables or words with spaces. Each item lasts one quarter note by default.",
  ],
  alignment: [
    "Measure alignment",
    "Match lyric measures to the music with barlines.",
    "Each 「|」 in the lyrics starts the next measure of text. You can omit trailing measures with no lyrics. The lyrics cannot contain more measures than the music.",
  ],
  verses: [
    "Multiple verses",
    "Display multiple lines of lyrics under one measure.",
    "Separate verses within a measure with 「&」. Each line has its own timing. Keep the same number of lines in every measure, leaving empty lines between separators when needed.",
  ],
  lyricDuration: [
    "Lyric duration",
    "Set when the next syllable begins.",
    "With a quarter note as one beat, 「q{soft}」 lasts half a beat and 「h{home}」 lasts two. Put the prefix outside the braces around an English word.",
  ],
  englishWords: [
    "English words",
    "Enclose an English word in braces to set its duration.",
    "Enter plain words without braces for the default duration. For other values, put the prefix outside the braces. In 4/4, 「h{Twinkle}」 lasts two beats and 「q{star}」 lasts half a beat.",
  ],
  lyricGap: [
    "Lyric gaps",
    "Leave a timed gap in the lyrics.",
    "Use 「0」 for a quarter-note gap or 「q0」 for an eighth-note gap. The first word in the example starts on beat two.",
  ],
  lyricFraction: [
    "Fractional lyric timing",
    "Time a syllable or gap in fractions of a quarter note.",
    "Use 「1/3$0$」 to leave a gap of one third of a quarter note. The following 「1/3${la}$」 gives the syllable la the same duration.",
  ],
  lineBreak: [
    "Line breaks",
    "Use line breaks for readability and barlines for timing.",
    "A lyrics block can span several lines. A line break separates words. Only 「|」 starts the next measure. Keep comments outside the lyrics block.",
  ],
  generalAccent: [
    "Accent",
    "Give the marked note a stronger attack.",
    "Place 「^>」 before the note. Give the marked note a stronger attack.",
  ],
  generalMarcato: [
    "Marcato",
    "The upward wedge indicates a stronger accent.",
    "Place 「^bz」 before the note. The upward wedge indicates a stronger accent.",
  ],
  generalTenuto: [
    "Tenuto",
    "Hold the note for its full written value.",
    "Place 「^-」 before the note. Hold the note for its full written value.",
  ],
  generalStaccato: [
    "Staccato",
    "Separate the note from the next one.",
    "Place 「^.」 before the note. Separate the note from the next one.",
  ],
  generalStaccatissimo: [
    "Staccatissimo",
    "Play the note even shorter than staccato.",
    "Place 「^!」 before the note. Play the note even shorter than staccato.",
  ],
  generalTurn: [
    "Turn",
    "Ornament the main note with its upper and lower neighbors.",
    "Place 「^t」 before the note. Ornament the main note with its upper and lower neighbors.",
  ],
  generalInvertedTurn: [
    "Inverted turn",
    "Begin the turn with the lower neighbor.",
    "Place 「^t'」 before the note. Begin the turn with the lower neighbor.",
  ],
  generalShortTrill: [
    "Short trill",
    "Alternate rapidly between the note and its upper neighbor.",
    "Place 「^r」 before the note. Alternate rapidly between the note and its upper neighbor.",
  ],
  generalFermata: [
    "Fermata",
    "Hold the note beyond its written value.",
    "Place 「^f」 before the note. Hold the note beyond its written value.",
  ],
  erhuDetachedBowing: [
    "Detached bowing",
    "Use a short, detached bow stroke.",
    "Place 「^.」 before the note. Use a short, detached bow stroke.",
  ],
  erhuBowTremolo: [
    "Bow tremolo",
    "Alternate bow directions rapidly. Three strokes mark the tremolo.",
    "Place 「^l」 before the note. Alternate bow directions rapidly. Three strokes mark the tremolo.",
  ],
  erhuConnectingSlide: [
    "Connecting slide",
    "Slide continuously from the preceding note to the marked pitch.",
    "Put 「^lh」 before the destination note. Here the slide runs from 3 to 5. Slide continuously from the preceding note to the marked pitch.",
  ],
  erhuOutwardBow: [
    "Outward bow",
    "Draw the bow outward. A squared arch marks the stroke.",
    "Place 「^lg」 before the note. Draw the bow outward. A squared arch marks the stroke.",
  ],
  erhuInwardBow: [
    "Inward bow",
    "Push the bow inward. A V-shaped sign marks the stroke.",
    "Place 「^tg」 before the note. Push the bow inward. A V-shaped sign marks the stroke.",
  ],
  erhuRicochetBowing: [
    "Ricochet bowing",
    "Let the bow rebound. A hooked sign marks the stroke.",
    "Place 「^pg」 before the note. Let the bow rebound. A hooked sign marks the stroke.",
  ],
  erhuFirstFinger: [
    "First finger",
    "Stop the string with the left index finger.",
    "Place 「^1」 before the note. Stop the string with the left index finger.",
  ],
  erhuSecondFinger: [
    "Second finger",
    "Stop the string with the left middle finger.",
    "Place 「^2」 before the note. Stop the string with the left middle finger.",
  ],
  erhuThirdFinger: [
    "Third finger",
    "Stop the string with the left ring finger.",
    "Place 「^3」 before the note. Stop the string with the left ring finger.",
  ],
  erhuFourthFinger: [
    "Fourth finger",
    "Stop the string with the left little finger.",
    "Place 「^4」 before the note. Stop the string with the left little finger.",
  ],
  erhuNaturalHarmonic: [
    "Natural harmonic",
    "An open circle marks a natural harmonic.",
    "Place 「^zr」 before the note. An open circle marks a natural harmonic.",
  ],
  erhuArtificialHarmonic: [
    "Artificial harmonic",
    "An open diamond marks an artificial harmonic.",
    "Place 「^rg」 before the note. An open diamond marks an artificial harmonic.",
  ],
  erhuPizzicato: [
    "Pizzicato",
    "Pluck the string. A plus sign marks the note.",
    "Place 「^bx」 before the note. Pluck the string. A plus sign marks the note.",
  ],
  erhuSlideUp: [
    "Slide up",
    "Slide up into the note. A rising curve appears to its left.",
    "Place 「^sh」 before the note. Slide up into the note. A rising curve appears to its left.",
  ],
  erhuSlideDown: [
    "Slide down",
    "Slide down into the note. A falling curve appears to its left.",
    "Place 「^xh」 before the note. Slide down into the note. A falling curve appears to its left.",
  ],
  erhuFingerPadSlide: [
    "Finger-pad slide",
    "A dot on the slide mark identifies a finger-pad slide.",
    "Place 「^dh」 before the note. A dot on the slide mark identifies a finger-pad slide.",
  ],
  erhuLongUpwardSlide: [
    "Long upward slide",
    "A long rising line to the right marks a slide up from the note.",
    "Place 「^ds」 before the note. A long rising line to the right marks a slide up from the note.",
  ],
  erhuLongDownwardSlide: [
    "Long downward slide",
    "A long falling line to the right marks a slide down from the note.",
    "Place 「^dx」 before the note. A long falling line to the right marks a slide down from the note.",
  ],
  erhuLowerReturnSlide: [
    "Lower return slide",
    "Slide down and return to the original pitch.",
    "Place 「^hx」 before the note. Slide down and return to the original pitch.",
  ],
  erhuUpperReturnSlide: [
    "Upper return slide",
    "Slide up and return to the original pitch.",
    "Place 「^hs」 before the note. Slide up and return to the original pitch.",
  ],
  erhuUpperTrill: [
    "Upper trill",
    "A short wavy sign indicates a trill with the upper neighbor.",
    "Place 「^sc」 before the note. A short wavy sign indicates a trill with the upper neighbor.",
  ],
  erhuLowerTrill: [
    "Lower trill",
    "A downward bend in the wavy sign indicates the lower neighbor.",
    "Place 「^xc」 before the note. A downward bend in the wavy sign indicates the lower neighbor.",
  ],
  erhuOpenString: [
    "Open string",
    "A zero above the note indicates an open string.",
    "Place 「^kx」 before the note. A zero above the note indicates an open string.",
  ],
  erhuInnerString: [
    "Inner string",
    "Play on the inner string. The score shows the inner-string symbol.",
    "Place 「^nx」 before the note. Play on the inner string. The score shows the inner-string symbol.",
  ],
  erhuOuterString: [
    "Outer string",
    "Play on the outer string. The score shows the outer-string symbol.",
    "Place 「^wx」 before the note. Play on the outer string. The score shows the outer-string symbol.",
  ],
  erhuBreathMark: [
    "Breath mark",
    "A comma-shaped sign indicates a brief pause.",
    "Place 「^jx」 before the note. A comma-shaped sign indicates a brief pause.",
  ],
  erhuHookedPluck: [
    "Hooked pluck",
    "A short vertical stroke with a hook marks a hooked pluck.",
    "Place 「^gx」 before the note. A short vertical stroke with a hook marks a hooked pluck.",
  ],
  ruanTremoloPicking: [
    "Tremolo picking",
    "Three strokes indicate rapid repeated picking on one pitch.",
    "Place 「^l」 before the note. Three strokes indicate rapid repeated picking on one pitch.",
  ],
  ruanSlide: [
    "Slide",
    "Connect the preceding note to the destination pitch with a slide.",
    "Put 「^lh」 before the destination note. Here the slide runs from 3 to 5. Connect the preceding note to the destination pitch with a slide.",
  ],
  ruanHarmonic: [
    "Harmonic",
    "An open circle above the note indicates a harmonic.",
    "Place 「^zr」 before the note. An open circle above the note indicates a harmonic.",
  ],
  ruanStrum: [
    "Strum",
    "A group of crossed arrows indicates a strum.",
    "Place 「^sx」 before the chord. A group of crossed arrows indicates a strum.",
  ],
  ruanArpeggio: [
    "Arpeggio",
    "Play the chord tones in succession. The wavy line has no arrow.",
    "Place 「^py」 before the chord. Play the chord tones in succession. The wavy line has no arrow.",
  ],
  ruanAscendingArpeggio: [
    "Ascending arpeggio",
    "Play from low to high. The arrow points up.",
    "Place 「^pys」 before the chord. Play from low to high. The arrow points up.",
  ],
  ruanDescendingArpeggio: [
    "Descending arpeggio",
    "Play from high to low. The arrow points down.",
    "Place 「^pyx」 before the chord. Play from high to low. The arrow points down.",
  ],
  guzhengThumbTremolo: [
    "Thumb tremolo",
    "Three strokes indicate rapid repeated plucking with the thumb.",
    "Place 「^l」 before the note. Three strokes indicate rapid repeated plucking with the thumb.",
  ],
  guzhengMeasuredSlide: [
    "Measured slide",
    "The two pitches determine the direction of the slide.",
    "Put 「^lh」 before the destination note. Here the slide runs from 3 to 5. The two pitches determine the direction of the slide.",
  ],
  guzhengHarmonic: [
    "Harmonic",
    "A circle with a central dot above the note indicates a harmonic.",
    "Place 「^zr」 before the note. A circle with a central dot above the note indicates a harmonic.",
  ],
  guzhengSlideUp: [
    "Slide up",
    "Slide up into the note. A rising curve appears to its left.",
    "Place 「^sh」 before the note. Slide up into the note. A rising curve appears to its left.",
  ],
  guzhengSlideDown: [
    "Slide down",
    "Slide down into the note. A falling curve appears to its left.",
    "Place 「^xh」 before the note. Slide down into the note. A falling curve appears to its left.",
  ],
  guzhengStrumWithTremolo: [
    "Strum with tremolo",
    "Strum with the middle finger while playing thumb tremolo. Each group covers up to four consecutive notes in the measure.",
    "Place 「^sy」 before the note. Strum with the middle finger while playing thumb tremolo. Each group covers up to four consecutive notes in the measure.",
  ],
  guzhengStrum: [
    "Strum",
    "A downward arrow with three crossbars indicates a strum.",
    "Place 「^sx」 before the chord. A downward arrow with three crossbars indicates a strum.",
  ],
  guzhengDoubleThumbStroke: [
    "Double thumb stroke",
    "Pluck two adjacent strings outward with the thumb.",
    "Place 「^st」 before the chord. Pluck two adjacent strings outward with the thumb.",
  ],
  guzhengDoubleIndexStroke: [
    "Double index stroke",
    "Pluck two adjacent strings inward with the index finger.",
    "Place 「^sm」 before the chord. Pluck two adjacent strings inward with the index finger.",
  ],
  guzhengArpeggio: [
    "Arpeggio",
    "Play the chord tones in succession. The wavy line has no arrow.",
    "Place 「^py」 before the chord. Play the chord tones in succession. The wavy line has no arrow.",
  ],
  guzhengAscendingArpeggio: [
    "Ascending arpeggio",
    "Play from low to high. The arrow points up.",
    "Place 「^pys」 before the chord. Play from low to high. The arrow points up.",
  ],
  guzhengDescendingArpeggio: [
    "Descending arpeggio",
    "Play from high to low. The arrow points down.",
    "Place 「^pyx」 before the chord. Play from high to low. The arrow points down.",
  ],
  guzhengBeforeBeatFlourish: [
    "Before-beat flourish",
    "Play a quick thumb flourish before the beat without adding time.",
    "Place 「^bq」 before the note. Play a quick thumb flourish before the beat without adding time.",
  ],
  guzhengOnBeatFlourish: [
    "On-beat flourish",
    "Begin the flourish on the beat within the marked note’s duration.",
    "Place 「^zb」 before the note. Begin the flourish on the beat within the marked note’s duration.",
  ],
  guzhengAscendingGlissando: [
    "Ascending glissando",
    "Sweep from low to high. The arrow points up and to the right.",
    "Place 「^sg」 before the note. Sweep from low to high. The arrow points up and to the right.",
  ],
  guzhengDescendingGlissando: [
    "Descending glissando",
    "Sweep from high to low. The arrow points down and to the right.",
    "Place 「^xg」 before the note. Sweep from high to low. The arrow points down and to the right.",
  ],
  guzhengVibrato: [
    "Vibrato",
    "A short wavy line indicates left-hand vibrato.",
    "Place 「^cy」 before the note. A short wavy line indicates left-hand vibrato.",
  ],
  notesRests: [
    "Notes and rests",
    "Use 1 to 7 for scale degrees and 0 for a rest.",
    "Separate notes with spaces. In 「1 2 3 0」, play 1, 2 and 3 on the first three beats and rest on the fourth.",
  ],
  octaves: [
    "Octave marks",
    "An apostrophe shifts a note up an octave. A comma shifts it down.",
    "Place the mark after the digit. 「5,」 is an octave lower, with a dot below. 「1'」 is an octave higher, with a dot above. Repeat the mark for additional octaves.",
  ],
  accidentals: [
    "Accidentals",
    "Sharp, flat, double sharp, double flat and natural.",
    "Use 「#」 or 「b」 for a change of one semitone, and 「x」 or 「bb」 for two. These signs can come before or after the digit. The natural sign 「n」 must come first.",
  ],
  microtones: [
    "Microtones",
    "Raise or lower a note by 1/4 or 3/4 of a whole tone.",
    "Use 「qs」 or 「qf」 to raise or lower the pitch by a quarter tone. Use 「tqs」 or 「tqf」 for three quarter tones. Put each sign before the digit.",
  ],
  prefixes: [
    "Duration prefixes",
    "Set a note value before the digit. The default is a quarter note.",
    "Use 「w」 for a whole note and 「h」 for a half note. Shorter values use 「q」 for an eighth, 「s」 for a sixteenth, 「d」 for a 32nd and 「dd」 for a 64th note.",
  ],
  dotsDashes: [
    "Dots and dashes",
    "A dot adds half the note value. A dash adds a quarter note.",
    "In 4/4, 「1.」 lasts one and a half beats and 「3-」 lasts two. The value of a dot depends on the note. Each dash adds one quarter note.",
  ],
  tuplets: [
    "Tuplet",
    "Divide a fixed duration among a group of notes.",
    "Enclose the notes in 「$」 signs. With no prefix, 「$123$」 lasts one quarter note. Each of the three notes gets one third of a beat in 4/4.",
  ],
  tupletLength: [
    "Tuplet length",
    "Set the duration of the whole group before the first $.",
    "In 「q$123$」, the prefix 「q」 gives the group one eighth note. The three notes share half a beat in 4/4, so each takes one sixth of a beat.",
  ],
  bars: [
    "Barlines and repeats",
    "Separate measures, close a section or mark a repeat.",
    "Use 「|」 between measures and 「||」 to close a section. Put a repeated passage between 「|:」 and 「:|」.",
  ],
  dynamics: [
    "Dynamics",
    "Prefix a dynamic marking with a backslash.",
    "Place the dynamic before the note. In the example, 「\\p」 means soft, 「\\f」 means loud and 「\\sfz」 indicates a sudden accent. Start a crescendo with \\< or a diminuendo with \\>. Both appear below by default. Use \\<^ or \\>^ above, \\<_ or \\>_ below. End either with \\! after the last note. \\!^ and \\!_ also close the hairpin without changing its placement. Place the start before the first note. Separate signs from notes with spaces. Both 4 \\! | and 4 \\!| work, but 4\\! fails. Stay in the same part and voice across bars. Do not pair across &. Close one hairpin before starting another. Signs take no beats and accept no time offsets. Shift up or down one octave with \\8+ or \\8-, two with \\15+ or \\15-. End any octave line with \\8!.",
  ],
  articulations: [
    "Articulations",
    "Mark staccato, accent or tenuto before a note.",
    "The example starts with staccato on 「^. 1」, an accent on 「^> 2」 and tenuto on 「^- 3」. Each mark applies to the note that follows it.",
  ],
  grace: [
    "Grace notes",
    "Add small notes before or after the main note.",
    "Write both markings before the main note. In 「^q{2} ^h{3} 1」, play 2 as a grace note before 1, then play 3 as a grace note after it.",
  ],
  folk: [
    "Instrument techniques",
    "Mark tremolo or a slide for the selected instrument.",
    "In erhu, ruan and guzheng modes, 「^l」 indicates bow tremolo, tremolo picking and thumb tremolo respectively. Put 「^lh」 before the destination of a slide, as in 「3 ^lh 5」.",
  ],
  quickStart: [
    "Twinkle, Twinkle, Little Star",
    "Enter a two-measure melody.",
    "Set the title, key, meter and tempo, then enter notes and lyrics.",
  ],
}

const syntax: typeof zhSyntax = {
  entries,
  sections: {
    metadata: "Score settings",
    notes: "Notes & octaves",
    duration: "Rhythm & tuplets",
    measures: "Chords & measures",
    expression: "Dynamics & marks",
    lyrics: "Lyrics",
    tech: "Techniques",
    ref: "Quick reference",
    start: "Quick start",
    general: "General",
    erhu: "Erhu",
    ruan: "Ruan",
    guzheng: "Guzheng",
  },
  heading: "Jianpu guide",
  sectionsTitle: "Sections",
  hideDetails: "Hide details",
  showDetails: "Show details",
  resizeNav: "Drag to resize the navigation pane. Double-click to reset.",
  resizeDetails: "Drag to resize the details pane. Double-click to reset.",
  search: "Search all entries",
  placeholder: "Search by name, notation or description",
  clear: "Clear search",
  noResults: "No matching entries",
  hint: "Search for a name or notation, such as “triplet” or “w0”.",
  all: "All",
  allSections: "All sections",
  allInstruments: "All instruments",
  collapse: "Collapse all groups",
  expand: "Expand all groups",
  name: "Name",
  notation: "Notation",
  description: "Description",
  close: "Close",
  listLabel: "Syntax entries",
  detailLabel: "Description and example",
  empty: "Expand a group to view its entries.",
  noPreview: "No entries to preview.",
  example: "Example input",
  copy: "Copy example",
  copied: "Example copied",
  copyError: "Select the example and copy it manually.",
  preview: "Score preview",
  zoom: "Enlarge score",
  play: "Play",
  stop: "Stop",
  loading: "Loading…",
  retry: "Retry",
  renderError: "The score preview is unavailable.",
  playError: "This example could not be played.",
  related: "Related entries",
  intro: "Enter the first two measures of “Twinkle, Twinkle, Little Star.” Copy the example into the Jianpu editor in the workspace to try it.",
  steps: [["Set up the score","Use 「title=」 for the title. The setting 「1=C」 assigns C to scale degree 1. The meter 「4/4」 gives each measure four beats. The tempo is 96 BPM."],["Enter the melody","Separate notes with spaces and measures with 「|」. The first measure contains four quarter notes. In the second, 「h5」 lasts two beats. Together with the two 6s, it fills the measure."],["Align the lyrics","Start a new line with 「/L:」 and end it with 「/」. In the second measure, 「h{star}」 lasts two beats and lines up with 「h5」."]],
  guideLinks: "Notation in this example",
}

export default syntax
