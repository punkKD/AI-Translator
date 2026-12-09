/**
 * AudioWorklet that converts mic audio into 16kHz Int16 mono PCM frames.
 *
 * Why not MediaRecorder? It produces WebM/Opus where only the first chunk
 * carries the container header, so later chunks can't be decoded on their
 * own. Raw PCM avoids that entirely and is exactly what Whisper wants.
 *
 * Lives in /public so Vite serves it as a real URL (worklets can't be
 * bundled as modules).
 */

const TARGET_RATE = 16000
// ~256ms of audio per message at 16kHz. Small enough for responsive VAD,
// large enough not to spam the socket.
const FRAME_SIZE = 4096
// Low-pass before downsampling: everything above 8 kHz (half of 16 kHz)
// would otherwise fold back down into the speech range as extra hiss.
const CUTOFF_HZ = 7200
const TAPS = 63

/** Windowed-sinc low-pass FIR (Blackman window), gain 1 at 0 Hz. */
function lowPass(rate) {
  const fc = CUTOFF_HZ / rate
  const m = (TAPS - 1) / 2
  const h = new Float32Array(TAPS)
  let sum = 0
  for (let i = 0; i < TAPS; i++) {
    const x = i - m
    const sinc = x === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * x) / (Math.PI * x)
    const w = 0.42 - 0.5 * Math.cos((2 * Math.PI * i) / (TAPS - 1)) + 0.08 * Math.cos((4 * Math.PI * i) / (TAPS - 1))
    h[i] = sinc * w
    sum += h[i]
  }
  for (let i = 0; i < TAPS; i++) h[i] /= sum
  return h
}

class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this._buffer = new Float32Array(FRAME_SIZE)
    this._offset = 0
    // Ratio between the hardware rate (often 48000) and our 16kHz target.
    this._ratio = sampleRate / TARGET_RATE
    this._readPos = 0
    // Only needed when the hardware rate is above 16 kHz (it almost always is).
    this._taps = this._ratio > 1 ? lowPass(sampleRate) : null
    this._history = new Float32Array(TAPS - 1)
  }

  /** The block, low-passed; keeps the last samples for the next block. */
  _filter(channel) {
    if (!this._taps) return channel
    const n = channel.length
    const ext = new Float32Array(this._history.length + n)
    ext.set(this._history)
    ext.set(channel, this._history.length)
    const out = new Float32Array(n)
    const h = this._taps
    for (let j = 0; j < n; j++) {
      let acc = 0
      for (let k = 0; k < TAPS; k++) acc += h[k] * ext[j + k]
      out[j] = acc
    }
    this._history = ext.slice(n)
    return out
  }

  process(inputs) {
    const input = inputs[0]
    if (!input || !input[0]) return true

    const channel = this._filter(input[0])

    // Linear-interpolation downsample. Good enough for speech, and far
    // cheaper than a proper polyphase filter.
    while (this._readPos < channel.length) {
      const idx = Math.floor(this._readPos)
      const frac = this._readPos - idx
      const a = channel[idx] ?? 0
      const b = channel[idx + 1] ?? a

      this._buffer[this._offset++] = a + (b - a) * frac
      this._readPos += this._ratio

      if (this._offset >= FRAME_SIZE) {
        this._flush()
      }
    }

    // Carry the fractional read position into the next render quantum.
    this._readPos -= channel.length

    return true
  }

  _flush() {
    const pcm16 = new Int16Array(this._offset)
    for (let i = 0; i < this._offset; i++) {
      const s = Math.max(-1, Math.min(1, this._buffer[i]))
      pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff
    }

    this.port.postMessage(pcm16.buffer, [pcm16.buffer])
    this._offset = 0
  }
}

registerProcessor('pcm-processor', PCMProcessor)
