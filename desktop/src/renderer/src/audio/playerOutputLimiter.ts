import { connect, type BaseContext } from 'tone'
import processorSource from './playerLimiter.worklet.js?raw'
import { PLAYER_OUTPUT_CEILING_DB } from '../utils/playerVolume'

const moduleLoads = new WeakMap<BaseAudioContext, Promise<void>>()

async function registerLimiter(context: BaseAudioContext): Promise<void> {
  const url = URL.createObjectURL(new Blob([processorSource], { type: 'text/javascript' }))
  try {
    await context.audioWorklet.addModule(url)
  } finally {
    URL.revokeObjectURL(url)
  }
}

export async function createPlayerOutputLimiter(context: BaseContext): Promise<AudioWorkletNode> {
  const rawContext = context.rawContext
  let moduleLoad = moduleLoads.get(rawContext)
  if (!moduleLoad) {
    moduleLoad = registerLimiter(rawContext).catch((error: unknown) => {
      moduleLoads.delete(rawContext)
      throw error
    })
    moduleLoads.set(rawContext, moduleLoad)
  }
  await moduleLoad

  const node = context.createAudioWorkletNode('score-trans-player-limiter', {
    channelCount: 2,
    channelCountMode: 'explicit',
    outputChannelCount: [2],
    processorOptions: { ceilingDb: PLAYER_OUTPUT_CEILING_DB },
  })
  connect(node, context.destination)
  return node
}

export function disposePlayerOutputLimiter(node: AudioWorkletNode): void {
  node.disconnect()
  node.port.postMessage('dispose')
  node.port.close()
}
