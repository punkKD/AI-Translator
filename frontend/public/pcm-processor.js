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

class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this._buffer = new Float32Array(FRAME_SIZE)
    this._offset = 0
    // Ratio between the hardware rate (often 48000) and our 16kHz target.
    this._ratio = sampleRate / TARGET_RATE
    this._readPos = 0
  }

  process(inputs) {
    const input = inputs[0]
    if (!input || !input[0]) return true

    const channel = input[0]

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
