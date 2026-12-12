import { notice, errorNotice, type LocalizedMessage } from '../i18n/notice'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { ApiError } from '../api/client'
import { parseJianpuPageSections } from '../utils/jianpuPageSections'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import { usePublicationState } from './usePublicationState'
import type { Ref } from 'vue'

interface OutputErrorsOptions {
  publication: ReturnType<typeof usePublicationState>
  jianpuText: Ref<string>
  errorLine: Ref<number>
}

export type ConvertAction = 'reset' | 'restore' | 'export' | 'render'
/** 把输出失败映射到编辑器行号。仅清理本次请求里确实缺失的文件。 */
export function useOutputErrors({ publication, jianpuText, errorLine }: OutputErrorsOptions) {
  const store = useWorkspaceStore()
  const message = useMessage()
  const log = useLogStore()
  const { setFinalSvgFileIds } = publication


  function handleMissingMusicxml(error: unknown): LocalizedMessage {
    const item = errorNotice(error)
    if (item.key !== 'issue.fileId' || item.params?.id !== store.musicxmlFileId) return item
    store.setMusicxml('', '')
    setFinalSvgFileIds([])
    return { key: 'convert.message.musicxmlStale' }
  }

  function extractErrorLine(error: unknown): number {
    const params = errorNotice(error).params
    const sectionLine = Number(params?.line)
    if (!Number.isInteger(sectionLine) || sectionLine < 1) return -1

    const sections = parseJianpuPageSections(jianpuText.value)
    if (sections.length === 1 && sections[0].markerLineIndex < 0) {
      return sectionLine - 1
    }

    const pageNumber = Number(params?.sourcePage)
    if (Number.isInteger(pageNumber) && pageNumber > 0) {
      const section = sections.find((s) => s.pageIndex === pageNumber - 1)
        ?? sections[pageNumber - 1]
      if (section) {
        const L = section.markerLineIndex
        if (L < 0) return sectionLine - 1
        if (section.pageIndex === 0 && L > 0) {
          return sectionLine <= L ? sectionLine - 1 : sectionLine
        }
        return L + sectionLine
      }
    }

    for (let i = 0; i < sections.length; i++) {
      const section = sections[i]
      if (!section.body.trim()) continue
      const bodyLineCount = section.body.split('\n').length
      if (sectionLine <= bodyLineCount) {
        const L = section.markerLineIndex
        if (L < 0) return sectionLine - 1
        if (i === 0 && L > 0) {
          return sectionLine <= L ? sectionLine - 1 : sectionLine
        }
        return L + sectionLine
      }
    }

    return sectionLine - 1
  }

  function isSyntaxValidationError(error: unknown): boolean {
    return error instanceof ApiError && error.code === 'jianpu_syntax'
  }

  function isMeasureCountValidationError(error: unknown): boolean {
    return error instanceof ApiError && error.code === 'jianpu_measure_count'
  }

  function handleJianpuOutputBlocked(action: ConvertAction, error: unknown): boolean {
    if (isMeasureCountValidationError(error)) {
      const detail = errorNotice(error)
      const label = { key: `convert.action.${action}` }
      errorLine.value = -1
      log.addError(notice('convert.message.measureCountBlockLog', { action: label, detail }))
      message.error(t('convert.message.measureCountBlockMsg', { action: label, detail }))
      return true
    }
    if (!isSyntaxValidationError(error)) return false
    errorLine.value = extractErrorLine(error)
    const label = { key: `convert.action.${action}` }
    log.addError(notice('convert.message.syntaxBlockLog', { action: label }))
    message.error(t('convert.message.syntaxBlockMsg', { action: label }))
    return true
  }

  return {
    handleMissingMusicxml, extractErrorLine,
    handleJianpuOutputBlocked,
  }
}
