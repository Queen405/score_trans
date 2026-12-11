/* global AudioWorkletProcessor, registerProcessor, sampleRate */

const LOOK_AHEAD_SECONDS = 0.01
const ATTACK_DB_PER_SECOND = 1500
const RELEASE_DB_PER_SECOND = 350
const LOUDNESS_WINDOW_SECONDS = 0.25
const MAX_MAKEUP_DB = 12
const LOUDNESS_COMPENSATION_DB = 1.5

class PlayerLimiter extends AudioWorkletProcessor {
  constructor({ processorOptions }) {
    super()
    this.ceilingDb = processorOptions.ceilingDb
    this.delay = Math.max(1, Math.round(sampleRate * LOOK_AHEAD_SECONDS))
    this.attackStep = ATTACK_DB_PER_SECOND / sampleRate
    this.releaseStep = RELEASE_DB_PER_SECOND / sampleRate
    this.left = new Float32Array(this.delay)
    this.right = new Float32Array(this.delay)
    this.peakFrames = new Float64Array(this.delay + 2)
    this.peakValues = new Float64Array(this.delay + 2)
    this.head = 0
    this.tail = 0
    this.frame = 0
    this.offset = 0
    this.gainDb = 0
    this.closed = false
    this.idleSeconds = 0
    this.resetMakeup()
    this.port.onmessage = ({ data }) => {
      if (data === 'dispose') this.closed = true
      if (data === 'reset-makeup') this.resetMakeup()
    }
  }

  resetMakeup() {
    this.referencePower = 0
    this.outputPower = 0
    this.makeupDb = 0
    this.limitedPhrase = false
  }

  updateMakeup(referenceEnergy, outputEnergy, frames) {
    const seconds = frames / sampleRate
    const mix = 1 - Math.exp(-seconds / LOUDNESS_WINDOW_SECONDS)
    this.referencePower += mix * (referenceEnergy / frames - this.referencePower)
    this.outputPower += mix * (outputEnergy / frames - this.outputPower)
    if (this.referencePower < 1e-5 || this.outputPower < 1e-8) return

    // The reference emulates the old playback level for metering only. The
    // actual output always uses the gain envelope and the peak ceiling.
    const errorDb = 10 * Math.log10(this.referencePower / this.outputPower)
    // A small compensation target for phrases that exceed full scale offsets
    // the energy removed from dense peaks. Quiet phrases stay at unity gain.
    const targetDb = this.limitedPhrase ? LOUDNESS_COMPENSATION_DB : 0
    const correction = Math.max(-12, Math.min(18, 12 * (errorDb + targetDb))) * seconds
    this.makeupDb = Math.max(0, Math.min(MAX_MAKEUP_DB, this.makeupDb + correction))
  }

  peakAhead(peak, outputFrame) {
    // A monotonic queue finds the strongest future peak after the attack ramp.
    // Subtracting the frame term lets every sample enter and leave once.
    const length = this.peakFrames.length
    while (this.head !== this.tail && this.peakFrames[this.head] < outputFrame) {
      this.head = (this.head + 1) % length
    }
    const weightedPeak = (peak > 0 ? 20 * Math.log10(peak) : -Infinity) - this.frame * this.attackStep
    while (this.head !== this.tail) {
      const previous = (this.tail + length - 1) % length
      if (this.peakValues[previous] > weightedPeak) break
      this.tail = previous
    }
    this.peakFrames[this.tail] = this.frame
    this.peakValues[this.tail] = weightedPeak
    this.tail = (this.tail + 1) % length
    return this.peakValues[this.head] + outputFrame * this.attackStep
  }

  process([input], [output]) {
    if (this.closed) return false
    const [outputLeft, outputRight] = output
    const inputLeft = input[0]
    const inputRight = input[1] ?? inputLeft
    let referenceEnergy = 0
    let outputEnergy = 0
    let inputPeak = 0

    for (let i = 0; i < outputLeft.length; i++) {
      const leftSample = inputLeft?.[i] ?? 0
      const rightSample = inputRight?.[i] ?? 0
      const peak = Math.max(Math.abs(leftSample), Math.abs(rightSample))
      inputPeak = Math.max(inputPeak, peak)
      const outputFrame = this.frame - this.delay
      const ahead = this.peakAhead(peak, outputFrame)
      if (outputFrame >= 0) {
        // Slider changes can reset makeup mid-note. Ramp that gain back down,
        // but always apply the peak constraint in time for the delayed sample.
        const makeupGain = Math.max(this.makeupDb, this.gainDb - this.attackStep)
        this.gainDb = Math.min(makeupGain, this.ceilingDb - ahead, this.gainDb + this.releaseStep)
        const gain = 10 ** (this.gainDb / 20)
        const left = this.left[this.offset]
        const right = this.right[this.offset]
        this.limitedPhrase ||= Math.abs(left) > 1 || Math.abs(right) > 1
        outputLeft[i] = left * gain
        outputRight[i] = right * gain
        referenceEnergy += (Math.min(1, left * left) + Math.min(1, right * right)) / 2
        outputEnergy += (outputLeft[i] ** 2 + outputRight[i] ** 2) / 2
      }
      this.left[this.offset] = leftSample
      this.right[this.offset] = rightSample
      this.offset = (this.offset + 1) % this.delay
      this.frame++
    }
    this.idleSeconds = inputPeak < 1e-5 ? this.idleSeconds + outputLeft.length / sampleRate : 0
    if (this.idleSeconds >= 0.15) this.resetMakeup()
    else this.updateMakeup(referenceEnergy, outputEnergy, outputLeft.length)
    return true
  }
}

registerProcessor('score-trans-player-limiter', PlayerLimiter)
