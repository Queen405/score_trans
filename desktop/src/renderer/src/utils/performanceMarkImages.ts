const images = import.meta.glob('../assets/marks/*.png', {
  eager: true,
  query: '?url',
  import: 'default',
}) as Record<string, string>

const shared: Record<string, string> = {
  accent: '01-erhu-accent.png',
  marcato: 'marcato.png',
  tenuto: '02-erhu-tenuto.png',
  staccato: '03-erhu-staccato.png',
  staccatissimo: '04-erhu-staccatissimo.png',
  turn: '05-erhu-turn.png',
  'inverted-turn': '06-erhu-inverted-turn.png',
  'trill-mark': '07-erhu-trill-mark.png',
  fermata: '08-erhu-fermata.png',
  slur: 'slur.png',
  'reverse-arpeggio': 'reverse-arpeggio.png',
}

const profiles: Record<string, Record<string, string>> = {
  erhu: {
    tremolo: '09-erhu-tremolo.png',
    'continuous-slide': '10-erhu-continuous-slide.png',
    'down-bow': '11-erhu-down-bow.png',
    'up-bow': '12-erhu-up-bow.png',
    'throw-bow': '13-erhu-throw-bow.png',
    'fingering-1': '14-erhu-fingering-1.png',
    'fingering-2': '15-erhu-fingering-2.png',
    'fingering-3': '16-erhu-fingering-3.png',
    'fingering-4': '17-erhu-fingering-4.png',
    'natural-harmonic': '18-erhu-natural-harmonic.png',
    'artificial-harmonic': '19-erhu-artificial-harmonic.png',
    pluck: '20-erhu-pluck.png',
    scoop: '21-erhu-scoop.png',
    plop: '22-erhu-plop.png',
    'finger-pad-slide': '23-erhu-finger-pad-slide.png',
    doit: '24-erhu-doit.png',
    falloff: '25-erhu-falloff.png',
    'lower-return-slide': '26-erhu-lower-return-slide.png',
    'upper-return-slide': '27-erhu-upper-return-slide.png',
    'upper-trill': '28-erhu-upper-trill.png',
    'lower-trill': '29-erhu-lower-trill.png',
    'open-string': '30-erhu-open-string.png',
    'inner-string': '31-erhu-inner-string.png',
    'outer-string': '32-erhu-outer-string.png',
    'breath-mark': '33-erhu-breath-mark.png',
    'hook-string': '34-erhu-hook-string.png',
    'tremolo-measure': '35-erhu-tremolo-measure.png',
  },
  ruan: {
    tremolo: '36-ruan-tremolo.png',
    'continuous-slide': '37-ruan-continuous-slide.png',
    'natural-harmonic': '38-ruan-natural-harmonic.png',
    'string-sweep': '39-ruan-string-sweep.png',
    arpeggio: '40-ruan-arpeggio.png',
    'tremolo-measure': '42-ruan-tremolo-measure.png',
  },
  guzheng: {
    tremolo: '43-guzheng-tremolo.png',
    'continuous-slide': '44-guzheng-continuous-slide.png',
    'natural-harmonic': '46-guzheng-natural-harmonic.png',
    scoop: '47-guzheng-scoop.png',
    plop: '48-guzheng-plop.png',
    'guzheng-sweep-tremolo': '49-guzheng-guzheng-sweep-tremolo.png',
    'string-sweep': '50-guzheng-string-sweep.png',
    'guzheng-double-tuo': '51-guzheng-guzheng-double-tuo.png',
    'guzheng-double-mo': '52-guzheng-guzheng-double-mo.png',
    arpeggio: '53-guzheng-arpeggio.png',
    'guzheng-board-front-flower': '54-guzheng-guzheng-board-front-flower.png',
    'guzheng-on-beat-flower': '55-guzheng-guzheng-on-beat-flower.png',
    'guzheng-ascending-scrape': '56-guzheng-guzheng-ascending-scrape.png',
    'guzheng-descending-scrape': '57-guzheng-guzheng-descending-scrape.png',
    'guzheng-vibrato': '58-guzheng-guzheng-vibrato.png',
    'guzheng-ornament-up-slide': '59-guzheng-guzheng-ornament-up-slide.png',
    'guzheng-ornament-down-slide': '60-guzheng-guzheng-ornament-down-slide.png',
    'tremolo-measure': '61-guzheng-tremolo-measure.png',
  },
}

export function performanceMarkImage(
  profileId: string | undefined,
  markId: string,
): string | undefined {
  const filename = profiles[profileId ?? '']?.[markId] ?? shared[markId]
  return filename ? images[`../assets/marks/${filename}`] : undefined
}
