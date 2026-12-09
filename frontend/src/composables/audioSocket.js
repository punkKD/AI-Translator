/**
 * Low-level mic capture + WebSocket connection to /translate/realtime.
 * Shared by useDictation (text view's mic) and useRealtimeStream (the
 * conversation interpreter), which differ only in what they DO with the
 * messages that come back -- the capture plumbing itself is identical.
 */
export function createAudioSocket({ onMessage, onError, onClose }) {
  let socket = null
  let audioContext = null
  let mediaStream = null
  let workletNode = null
  let sourceNode = null
  let manualStop = false
  let stoppedResolve = null

  // How long stop() waits for the server to finish the last transcript.
  const STOP_WAIT_MS = 20000

  function socketUrl() {
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${protocol}//${location.host}/translate/realtime`
  }

  function send(obj) {
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(obj))
    }
  }

  function teardownAudio() {
    workletNode?.port?.close?.()
    workletNode?.disconnect()
    sourceNode?.disconnect()
    mediaStream?.getTracks().forEach((track) => track.stop())
    audioContext?.close().catch(() => {})

    workletNode = null
    sourceNode = null
    mediaStream = null
    audioContext = null
  }

  async function start(config) {
    manualStop = false

    if (!navigator.mediaDevices?.getUserMedia) {
      onError(
        'Microphone access needs a secure connection (HTTPS). See the README for setting this up on your NAS.',
      )
      return false
    }

    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      })
    } catch (err) {
      onError(
        err.name === 'NotAllowedError'
          ? 'Microphone permission was denied.'
          : `Could not access the microphone: ${err.message}`,
      )
      return false
    }

    socket = new WebSocket(socketUrl())
    socket.binaryType = 'arraybuffer'

    socket.onopen = () => send({ type: 'config', ...config })
    socket.onmessage = (event) => {
      onMessage(event)
      if (stoppedResolve && typeof event.data === 'string' && event.data.includes('"stopped"')) {
        stoppedResolve()
      }
    }
    socket.onerror = () => onError('Lost connection to the translation server.')
    socket.onclose = () => {
      stoppedResolve?.()
      teardownAudio()
      onClose(manualStop)
    }

    try {
      audioContext = new AudioContext()
      await audioContext.audioWorklet.addModule('/pcm-processor.js')

      sourceNode = audioContext.createMediaStreamSource(mediaStream)
      workletNode = new AudioWorkletNode(audioContext, 'pcm-processor')

      workletNode.port.onmessage = ({ data }) => {
        if (socket?.readyState === WebSocket.OPEN) socket.send(data)
      }

      sourceNode.connect(workletNode)
      // Worklet must be connected to something to be pulled, but we don't
      // want to hear ourselves -- a zero-gain node terminates the graph.
      const silentGain = audioContext.createGain()
      silentGain.gain.value = 0
      workletNode.connect(silentGain)
      silentGain.connect(audioContext.destination)

      return true
    } catch (err) {
      onError(`Audio setup failed: ${err.message}`)
      stop()
      return false
    }
  }

  /**
   * Stops the mic at once. The server then finishes transcribing and
   * translating what was still in progress (usually the last words) and
   * says "stopped"; only then is the socket closed, so nothing is cut off.
   * Resolves when that's done -- every result has arrived by then.
   */
  function stop() {
    manualStop = true
    teardownAudio()
    const ws = socket
    if (ws?.readyState !== WebSocket.OPEN) {
      ws?.close()
      return Promise.resolve()
    }
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(timer)
        stoppedResolve = null
        ws.close()
        resolve()
      }
      const timer = setTimeout(done, STOP_WAIT_MS)
      stoppedResolve = done
      send({ type: 'stop' })
    })
  }

  return { start, stop, send }
}
