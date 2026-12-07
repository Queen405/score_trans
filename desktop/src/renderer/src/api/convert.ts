import { apiFetch, type ApiResult } from './client'
import type {
  MusicXmlToJianpuRequest,
  MusicXmlToJianpuResponse,
  MusicXmlBatchConvertRequest,
  MusicXmlBatchConvertResponse,
} from '../models/types'

export const convertApi = {
  musicxmlBatchToJianpu(req: MusicXmlBatchConvertRequest): Promise<ApiResult<MusicXmlBatchConvertResponse>> {
    return apiFetch('/convert/musicxml-to-jianpu/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },
  musicxmlToJianpu(req: MusicXmlToJianpuRequest): Promise<ApiResult<MusicXmlToJianpuResponse>> {
    return apiFetch('/convert/musicxml-to-jianpu', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },
}
