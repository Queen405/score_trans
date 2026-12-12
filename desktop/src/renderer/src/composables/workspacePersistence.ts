import { historyApi } from '../api/history'
import { notifyHistoryUpdated } from '../utils/historyEvents'
import { createWorkspacePersistence } from './persistence/coordinator'

export const workspacePersistence = createWorkspacePersistence(historyApi, notifyHistoryUpdated)
