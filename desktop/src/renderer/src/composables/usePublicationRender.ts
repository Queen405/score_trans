import { onScopeDispose } from 'vue'
import { renderApi } from '../api/render'
import { RenderRequestGate } from '../utils/renderRequestGate'
import type {
  BatchRenderRequest,
} from '../models/types'

export function usePublicationRender() {
  const gate = new RenderRequestGate()

  onScopeDispose(() => gate.dispose())

  return {
    batchA4: (req: BatchRenderRequest) => gate.current((signal) => renderApi.batchA4(req, signal)),
    cancel: () => gate.cancel(),
  }
}
