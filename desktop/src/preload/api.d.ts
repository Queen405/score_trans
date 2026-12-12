import type { BackendAPI } from './index'

declare global {
  interface Window {
    api: BackendAPI
  }
}
