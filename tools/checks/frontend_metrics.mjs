// 组件和普通模块共用统计方式。内部函数单独计算，避免把回调的分支算到外层。
export function functionMetrics(ts, node, endpoint, emit, lineOf) {
  let depth = 0
  let branches = 1

  function walk(part, level) {
    if (ts.isFunctionLike(part)) return
    const nested = ts.isIfStatement(part) || ts.isIterationStatement(part, false)
      || ts.isConditionalExpression(part) || ts.isSwitchStatement(part)
      || ts.isTryStatement(part)
    const logical = ts.isBinaryExpression(part) && [
      ts.SyntaxKind.AmpersandAmpersandToken,
      ts.SyntaxKind.BarBarToken,
      ts.SyntaxKind.QuestionQuestionToken,
    ].includes(part.operatorToken.kind)
    if (logical || ts.isCaseClause(part) || ts.isCatchClause(part)
      || (nested && !ts.isSwitchStatement(part) && !ts.isTryStatement(part))) branches++
    if (nested) {
      const chained = ts.isIfStatement(part) && ts.isIfStatement(part.parent)
        && part.parent.elseStatement === part
      if (!chained) level++
      depth = Math.max(level, depth)
    }
    ts.forEachChild(part, child => walk(child, level))
  }

  walk(node.body, 0)
  const length = lineOf(node.end - 1) - lineOf(node.getStart()) + 1
  emit(node, endpoint ? 'ENDPOINT' : 'FUNCTION', '', length)
  emit(node, 'DEPTH', '', depth)
  emit(node, 'ARGS', '', node.parameters.length)
  emit(node, 'COMPLEX', '', branches)
}
