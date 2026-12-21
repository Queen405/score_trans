import { nextTick, type Ref } from 'vue'

interface InputEmit {
  (event: 'update:modelValue', value: string): void
  (event: 'cursor-change', value: number): void
}

/** 当前光标前的 | 是否是独立小节线（非 ||、|:、:| 的一部分） */
function isStandaloneBarline(value: string, cursor: number): boolean {
  if (cursor > 0 && value[cursor - 1] === '|') {
    const before = cursor >= 2 ? value[cursor - 2] : ''
    const after = cursor < value.length ? value[cursor] : ''
    if (before === ':' || before === '|') return false
    if (after === '|' || after === ':') return false
    return true
  }
  return false
}

function isCursorInLineComment(value: string, cursor: number): boolean {
  const lineStart = value.lastIndexOf('\n', Math.max(0, cursor - 1)) + 1
  const linePrefix = value.slice(lineStart, cursor)
  return linePrefix.includes('//')
}

/** 每次输入只提交一次正文和光标。只有键盘插入能触发自动换行，外部回填不能重置转调基准。 */
export function useEditorInput(
  props: { modelValue: string; readOnly?: boolean },
  emit: InputEmit,
  textareaRef: Ref<HTMLTextAreaElement | null>,
  transposing: Ref<boolean>,
  scheduleKeyChangeCheck: (before: string, after: string) => void,
) {
  function emitCursorChange(): void {
    const element = textareaRef.value
    if (element) emit('cursor-change', element.selectionStart)
  }

  function handleEditorSelection(event: Event): void {
    const element = event.target as HTMLTextAreaElement
    if (element.selectionStart !== element.selectionEnd) emit('cursor-change', element.selectionStart)
  }

  let automaticBarlineNewline: number | null = null

  function onInput(e: Event): void {
    const target = e.target as HTMLTextAreaElement
    if (props.readOnly || transposing.value) {
      target.value = props.modelValue
      return
    }
    const value = target.value
    const cursor = target.selectionStart
    const input = e as InstanceType<typeof window.InputEvent>
    const typedCharacter = input.inputType === 'insertText' && !input.isComposing ? input.data : null
    // 此刻 props.modelValue 仍是编辑前的文本（emit 在下面才发生），
    // 它就是自动转调需要的旧调来源。
    const before = props.modelValue
    const previousBreak = automaticBarlineNewline
    automaticBarlineNewline = null

    let text = value
    let position = cursor
    if (
      typedCharacter === '*' &&
      previousBreak === cursor - 2 &&
      value.slice(cursor - 3, cursor) === '|\n*' &&
      /(?:^|[ \t])w0[ \t]*\|$/.test(value.slice(value.lastIndexOf('\n', cursor - 3) + 1, cursor - 2))
    ) {
      const suffix = value.slice(cursor)
      text = value.slice(0, cursor - 2) + '*' + (suffix && !suffix.startsWith('\n') ? '\n' : '') + suffix
      position--
    } else if (
      typedCharacter === '|' &&
      !isCursorInLineComment(value, cursor) &&
      isStandaloneBarline(value, cursor) &&
      (cursor >= value.length || value[cursor] !== '\n')
    ) {
      text = value.slice(0, cursor) + '\n' + value.slice(cursor)
      automaticBarlineNewline = cursor
      position++
    } else if (
      typedCharacter === ':' &&
      cursor >= 2 &&
      value[cursor - 1] === ':' &&
      value[cursor - 2] === '|' &&
      cursor < value.length &&
      value[cursor] === '\n'
    ) {
      text = value.slice(0, cursor) + value.slice(cursor + 1)
    }
    emit('update:modelValue', text)
    emit('cursor-change', position)
    if (text !== value) {
      void nextTick(() => {
        const el = textareaRef.value
        if (el) el.selectionStart = el.selectionEnd = position
      })
    }
    scheduleKeyChangeCheck(before, text)
  }

  return {
    onInput, emitCursorChange, handleEditorSelection
  }
}
