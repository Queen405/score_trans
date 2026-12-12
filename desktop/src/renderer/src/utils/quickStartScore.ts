import { tokenizeJianpuLine } from './jianpuSyntax'

/** 快速入门共用的分页示例。行号和语法着色都从同一份正文生成。 */
export const quickStartExample = String.raw`// @page 1 name="卡农1.png"
// @part 1 name="Piano"
title=卡农
tempo=82
1=C
4/4
h3 h2 |
h1 h7, |
h6, h5, |
h6, h7, |
h[3'+5] \p h[2'+5] |
h[1'+3] h[7+3] |
h[6+1] h[5+1] |
h[6+1] h[7+2] |
h[3'+5] [2'+5] 4 |
h1' 7 5 |
h6 5 3 |
h[6+4] [5+2] 4 |
q1' q7 q1' q3 5 7 |
1' 3' q5' q3' q5' q6' |
q4' q3' q2' q4' q3' q2' q1' q7 |
q6 q4 1' q7 q5 q1' q7 |
q1' q7 q1' q3 5 7 |
1' q3' q1' q5' q3' q5' q6' |
q4' q3' q2' q4' q3' q2' q1' q7 |
// @part 2 name="Piano"
1=C
4/4
h1, h5,, |
h6,, h3,, |
h4,, h5,, |
h4,, h5,, |
h1, h5,, |
h6,, h3,, |
h4,, h1, |
h4,, h5,, |
q1, q5, q1 q3 q7,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q5,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q5,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
// @page 2 name="卡农2.png"
// @part 1 name="Piano"
1=C
tempo=82
4/4
q6 q5 4 q1'. s5 q7 s2' s5 |
q3'. s5 s3' s2' s1' s2' q2'. s3' s4' s3' s2' s3' |
q1'. s1' q1' s7 s1' q7 s5 s3 q3 q5 |
6 q7 q1' 5 q3 q5 |
[6+4] s4 s6 q1' q1'. s7 s7 s1' s2' s5 |
q3'. s5 s3' s2' s1' s2' q2'. s3' s4' s3' s2' s3' |
q1'. s1' q1' s7 s1' q7 s5 s3 q3 q5 |
6 q7 q1' 5 q3 q5 |
[6+4] s4 s6 q1' q1'. s7 s7 s1' s2' s5 |
q5' s3' s4' q5' s3' s4' s5' s7 s6 s7 s1' s2' s3' s4' |
q3' s1' s2' q3' s3 s4 s5 s6 s5 s4 s5 s1' s7 s1' |
q6 s1' s7 q6 s5 s4 s5 s4 s3 s4 s5 s6 s7 s1' |
q6 s1' s7 q1' s7 s1' s7 s6 s7 s1' s2' s3' s4' s5' |
q5' s3' s4' q5' s3' s4' s5' s7 s6 s7 s1' s2' s3' s4' |
q3' s1' s2' q3' s3 s4 s5 s6 s5 s4 s5 s1' s7 s1' |
// @part 2 name="Piano"
1=C
4/4
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q7,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q5,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q5, 1 q5,, q2, 7, |
q6,, q3, 1 q3,, q3, 5, |
q4,, q1, 6, q1, q5, 1 |
q4,, q1, 6, q5,, q2, 7, |
q1, q5, 1 q5,, q2, 7, |
q6,, q3, 1 q2,, q3, 5, |
// @page 3 name="卡农3.png"
// @part 1 name="Piano"
1=C
tempo=82
4/4
q6 s1' s7 q6 s5 s4 s5 s4 s3 s4 s5 s6 s7 s1' |
q6 s1' s7 q1' s7 s1' s7 s6 s7 s1' s2' s3' s4' s5' |
q3' s1' s2' q3' s2' s1' s2' s7 s1' s2' s3' s2' s1' s7 |
q1' s6 s7 q1' s2 s2 s3 s4 s3 s2 s3 s1' s7 s1' |
q6 s1' s7 q6 s5 s4 s5 s4 s3 s4 s5 s6 s7 s1' |
q6 s1' s7 q1' s7 s6 s7 s1' s2' s1' s7 s1' s6 s7 |
w1' |
w0 |
w0 |
w0 |
q0 s3' s4' q5' q3' q0 s2' s3' q4' q2' |
q0 s1' s2' q3' q1' q0 q1' q7 s3' s2' |
q0 s6 s7 q1' q6 q0 s5 s6 q1' q5 |
q0 s6 s7 q1' s7 s6 s0 s5 s6 s7 q2' q7 |
q0 s3' s4' q5' q3' q0 s2' s3' q4' q2' |
// @part 2 name="Piano"
1=C
4/4
q4,, q1, 6, q1, q5, 1 |
q4,, q1, 6, q5,, q2, 7, |
q1, q5, 1 q5,, q2, 7, |
q6,, q3, 1 ^. q4,, q3, 5, |
q4,, q1, 6, q1, q5, 1 |
q4,, q1, 6, q5,, q2, 7, |
q1, q5, q1 q3 q5,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q5, q1 q3 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q5,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q5,, q2, q5, q7, |
// @page 4 name="卡农4.png"
// @part 1 name="Piano"
1=C
tempo=82
4/4
s0 s6 s1' s2' q3' q1' q0 s5' s4' q3' q5' |
q6' s6' s5' q4' q6' q5' s5' s4' q3' q5' |
s6' s5' s4' s6' s5' s4' s6' s5' s7' s6' q5' s7 s1' s2' s5 |
[3'+5] s3' s2' s1' s2' q2'. s3' s3' s4' s2' s3' |
s2'. d1' s1' d7 d1' d3 d5 d7 d1' d3' d5' d7' d1'' d7' d6' d5' d4' d5' d4' d3' d2' d3' d2' d1' d7 d1' d7 d6 d5 |
s6 s5 s4 s5 s6 s4 s6 s1' s7 s6 s5 s1' s1' s5 s2' s5 |
[3'+1'] q3' q4' q5' q6' q5' q4' |
[3'+1'] q1' q2' q3' q4' q3' q2' |
[1'+4] s6 s7 s1' s1' s1' q1' s1' s1' s1' s7 s1' |
// @part 2 name="Piano"
1=C
4/4
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q5,, q2, q5, q7, |
s6,, s3, s6, s1 s3,, s3, s5, s7, s4,, s1, s4, s6, s1, s3, s5, s1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q5,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
// @page 5 name="卡农5.png"
// @part 1 name="Piano"
1=C
tempo=82
4/4
[6+4] s4 s6 s1' s2' s1' q7 s7 s7 s1' s2' s5 |
[3'+1'] q3' q4' q5' q6' q5' q4' |
[3'+1'] q1' q2' q3' q4' q3' q2' |
[1'+4] s6 s7 s1' s1' s1' q1' s1' s1' s1' s7 s1' |
[6+4] s4 s6 s1' s2' s1' q7 s7 s7 s1' s2' s5 |
h3' h2' |
h1' h7 |
h6 h5 |
h6 h7 |
h3' h2' |
h1' h7 |
h6 h5 |
h6 h7 |
w[1'+3] |
// @part 2 name="Piano"
1=C
4/4
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q3, q5, q1 q5,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q5, q1 q3 q7,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
q1, q5, q1 q3 q7,, q2, q5, q7, |
q6,, q3, q6, q1 q3,, q3, q5, q7, |
q4,, q1, q4, q6, q1, q3, q5, q1 |
q4,, q1, q4, q6, q5,, q2, q5, q7, |
w[5,+1,] |`

export const quickStartLines = quickStartExample.split('\n').map((line) =>
  tokenizeJianpuLine(line).flatMap((token): Array<{ text: string; type: string }> => {
    if (token.type !== 'metadata') return [token]
    if (token.text.trimStart().startsWith('//')) {
      return token.text.split(/("(?:[^"\\]|\\.)*")/).map((text, index) => ({
        text,
        type: index % 2 === 0 ? 'comment' : 'string',
      }))
    }
    const assignment = /^(title|tempo)(=.*)$/.exec(token.text)
    return assignment
      ? [{ text: assignment[1], type: 'metadata' }, { text: assignment[2], type: 'plain' }]
      : [token]
  }),
)
export const quickStartLineNumbers = quickStartLines.map((_, index) => index + 1).join('\n')
