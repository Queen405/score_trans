export const expressionSyntax = {
  crescendo: [
    "Crescendo",
    "Gradually increase intensity.",
    "Place 「\\<」 before the first note and 「\\!」 after the last. Use spaces. The example continues across two measures in the same voice.",
  ],
  diminuendo: [
    "Diminuendo",
    "Gradually decrease intensity.",
    "Use 「\\>」 before the first note and 「\\!」 after the last. For either hairpin, add 「^」 above or 「_」 below, e.g. 「\\>^」 or 「\\>_」.",
  ],
  octaveLine: [
    "Octave lines",
    "Change sounding pitch while keeping the written notes.",
    "Use 「\\8+」 or 「\\8-」 for one octave up or down, 「\\15+」 or 「\\15-」 for two. End with 「\\8!」.",
  ],
  soft: [
    "Soft dynamics",
    "More p letters indicate a softer dynamic.",
    "Put a backslash before the dynamic marking and place it before the note. The example grows progressively louder from 「\\ppp」 through 「\\pp」 to 「\\p」.",
  ],
  medium: [
    "Mezzo piano and mezzo forte",
    "Use mp for moderately soft and mf for moderately loud.",
    "Write 「\\mp」 for mezzo piano and 「\\mf」 for mezzo forte. The example starts moderately soft on 1 and changes to moderately loud on 3.",
  ],
  loud: [
    "Loud dynamics",
    "More f letters indicate a louder dynamic.",
    "Place the marking before the note. 「\\f」 means forte and 「\\ff」 means fortissimo. Add up to four f letters for progressively stronger dynamics.",
  ],
  sudden: [
    "Sudden dynamics",
    "Mark a sudden accent or an immediate drop in volume.",
    "Use 「\\fp」 for a loud attack followed immediately by soft playing, 「\\sfz」 for a sudden accent and 「\\sfp」 for an accent followed by soft playing.",
  ],
  emphasis: [
    "Dynamic accents",
    "Emphasize a particular note.",
    "Place 「\\sf」 (sforzando), 「\\fz」 (forzando) or 「\\rfz」 (rinforzando) before the note. The score displays the abbreviation you enter.",
  ],
} satisfies Record<string, [string, string, string]>
