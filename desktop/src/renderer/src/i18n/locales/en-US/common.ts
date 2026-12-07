import type zhCommon from '../zh-CN/common'

const common: typeof zhCommon = {
  language: {
    label: 'Language',
    interface: 'Interface language',
  },
  action: {
    cancel: 'Cancel',
    save: 'Save',
    close: 'Close',
    delete: 'Delete',
    copy: 'Copy',
    copied: 'Copied',
    copyFailed: 'Copy failed, please try again',
    open: 'Open',
    browse: 'Browse',
    apply: 'Apply',
    continue: 'Continue',
    stop: 'Stop',
    play: 'Play',
    pause: 'Pause',
    clear: 'Clear',
  },
  state: {
    loading: 'Loading…',
  },
  field: {
  },
  hint: {
  },
  apiKeyMissing: {
    title: 'API Key Not Configured',
    messageOcr: 'The OCR text recognition feature requires an OCR API key. Please configure it in Settings.',
    messageAi: 'AI vision transcription requires an AI API key. Please configure it in Settings.',
    messageAssistant: 'The AI workbench assistant requires an AI assistant API key. Please configure it in Settings.',
    messageDefault: 'This feature requires an API key. Please configure it in Settings.',
    goSettings: 'Go to Settings',
  },
}

export default common
