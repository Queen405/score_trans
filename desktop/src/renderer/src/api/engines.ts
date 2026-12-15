import { apiFetch, type ApiResult } from './client'
import type { components } from '../models/openapi'

type Schemas = components['schemas']
export type EngineAction = Schemas['EngineAction']
export type Engine = EngineAction['engine']
export type Engines = Schemas['Engines']
export const engineStatus = (): Promise<ApiResult<Engines>> => apiFetch<Engines>('/settings/engines')
export const changeEngine = (json: EngineAction): Promise<ApiResult<Engines>> =>
  apiFetch<Engines>('/settings/engines', { method: 'POST', json })
