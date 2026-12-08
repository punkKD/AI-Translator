<script setup>
import { computed, ref, watch } from 'vue'

/**
 * The photo with each translation painted over the text it replaces, in
 * the place, angle and roughly the colours of the original -- read the
 * sign, not a list.
 *
 * Positions are percentages of the image and font sizes are container
 * units (cqw), so the same layout works at any display size, from the
 * inline preview to full screen.
 */
const props = defineProps({
  src: { type: String, required: true },
  size: { type: Object, required: true }, // natural { width, height }
  regions: { type: Array, required: true }, // [{ text, vertices }]
  results: { type: Array, required: true }, // [{ regionIndex, translated_text, ... }]
  showOriginal: { type: Boolean, default: false }, // hide labels: the photo as taken
  active: { type: Number, default: -1 }, // regionIndex currently picked
  maxHeight: { type: String, default: '320px' },
})
const emit = defineEmits(['pick'])

// Colours sampled from the photo under each region: label background =
// the surrounding surface, text = whichever of dark/light reads on it.
const colours = ref({})

const CJK = /[ᄀ-ᇿ⺀-鿿가-힯豈-﫿＀-￯]/

function geometry(vertices) {
  const [a, b, c, d] = vertices.length >= 4 ? vertices : boundsAsCorners(vertices)
  const width = Math.hypot(b.x - a.x, b.y - a.y)
  const height = Math.hypot(d.x - a.x, d.y - a.y) || Math.hypot(c.x - b.x, c.y - b.y)
  const cx = (a.x + b.x + c.x + d.x) / 4
  const cy = (a.y + b.y + c.y + d.y) / 4
  const angle = (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI
  // Detection boxes hug the glyphs; grow a little so no edge of the
  // original peeks out from under the label.
  const pad = height * 0.08
  return { width: width + 2 * pad, height: height + 2 * pad, cx, cy, angle }
}

function boundsAsCorners(vertices) {
  const xs = vertices.map((v) => v.x)
  const ys = vertices.map((v) => v.y)
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  return [{ x: x0, y: y0 }, { x: x1, y: y0 }, { x: x1, y: y1 }, { x: x0, y: y1 }]
}

/** Largest font (in image pixels) at which `text` roughly fills w x h. */
function fitFont(text, w, h) {
  // Average advance per character in em: CJK is square, Latin ~0.55.
  let ems = 0
  for (const ch of text) ems += CJK.test(ch) ? 1.05 : 0.58
  ems = Math.max(ems, 1)
  w *= 0.9 // the label's side padding
  const lineHeight = 1.15
  // Area fit: lines * lineHeight * f = h and ems * f = lines * w.
  const byArea = Math.sqrt((w * h) / (ems * lineHeight)) * 0.9
  return Math.max(4, Math.min(byArea, h / lineHeight, w / 1.2))
}

const labels = computed(() => {
  const { width: W, height: H } = props.size
  if (!W || !H || props.showOriginal) return []
  return props.results
    .filter((r) => props.regions[r.regionIndex]?.vertices?.length >= 2)
    .map((r) => {
      const region = props.regions[r.regionIndex]
      const g = geometry(region.vertices)
      const text = r.translated_text
      const font = fitFont(text, g.width, g.height)
      const colour = colours.value[r.regionIndex]
      return {
        index: r.regionIndex,
        text,
        style: {
          left: `${((g.cx - g.width / 2) / W) * 100}%`,
          top: `${((g.cy - g.height / 2) / H) * 100}%`,
          width: `${(g.width / W) * 100}%`,
          height: `${(g.height / H) * 100}%`,
          transform: `rotate(${g.angle.toFixed(1)}deg)`,
          fontSize: `${((font / W) * 100).toFixed(3)}cqw`,
          ...(colour ? { background: colour.bg, color: colour.fg } : {}),
        },
      }
    })
})

const frameStyle = computed(() => {
  const { width: W, height: H } = props.size
  if (!W || !H) return {}
  return {
    aspectRatio: `${W} / ${H}`,
    // As wide as possible without the height going past maxHeight.
    width: `min(100%, calc(${props.maxHeight} * ${(W / H).toFixed(4)}))`,
  }
})

// Sample once per photo + result set, on a small copy of the image.
watch(
  () => [props.src, props.results.map((r) => r.regionIndex).join(',')],
  async () => {
    colours.value = {}
    if (!props.results.length) return
    const image = new Image()
    image.src = props.src
    try {
      await image.decode()
    } catch {
      return
    }
    const scale = Math.min(1, 480 / Math.max(image.naturalWidth, image.naturalHeight))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
    // Vision's coordinates are in the photo's own pixels, which the
    // decoded image matches (both honour the EXIF orientation).
    const sx = canvas.width / (props.size.width || image.naturalWidth)
    const sy = canvas.height / (props.size.height || image.naturalHeight)
    const next = {}
    for (const r of props.results) {
      const region = props.regions[r.regionIndex]
      if (!region?.vertices?.length) continue
      next[r.regionIndex] = sampleColours(ctx, region.vertices, sx, sy, canvas)
    }
    colours.value = next
  },
  { immediate: true },
)

/**
 * The background is the most common colour in the box (text strokes are
 * the minority); text colour is dark or light by contrast with it.
 */
function sampleColours(ctx, vertices, sx, sy, canvas) {
  const xs = vertices.map((v) => v.x * sx)
  const ys = vertices.map((v) => v.y * sy)
  const x = Math.max(0, Math.floor(Math.min(...xs)))
  const y = Math.max(0, Math.floor(Math.min(...ys)))
  const w = Math.min(canvas.width - x, Math.ceil(Math.max(...xs)) - x)
  const h = Math.min(canvas.height - y, Math.ceil(Math.max(...ys)) - y)
  if (w <= 0 || h <= 0) return null
  const data = ctx.getImageData(x, y, w, h).data
  const buckets = new Map()
  for (let i = 0; i < data.length; i += 4) {
    // Coarse buckets so slightly varying pixels of one surface group up.
    const key = ((data[i] >> 4) << 8) | ((data[i + 1] >> 4) << 4) | (data[i + 2] >> 4)
    const b = buckets.get(key) || { n: 0, r: 0, g: 0, b: 0 }
    b.n++
    b.r += data[i]
    b.g += data[i + 1]
    b.b += data[i + 2]
    buckets.set(key, b)
  }
  let best = null
  for (const b of buckets.values()) if (!best || b.n > best.n) best = b
  const [r, g, b] = [best.r / best.n, best.g / best.n, best.b / best.n].map(Math.round)
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
  return {
    bg: `rgb(${r}, ${g}, ${b})`,
    fg: luminance > 0.55 ? '#16201d' : '#f6faf8',
  }
}
</script>

<template>
  <div class="frame" :style="frameStyle">
    <img :src="src" alt="" class="photo" draggable="false" />
    <button
      v-for="label in labels"
      :key="label.index"
      class="label"
      :class="{ active: label.index === active }"
      :style="label.style"
      @click="emit('pick', label.index)"
    >
      <span>{{ label.text }}</span>
    </button>
  </div>
</template>

<style scoped>
.frame {
  position: relative;
  container-type: inline-size;
  margin: 0 auto;
  border-radius: 14px;
  overflow: hidden;
  background: var(--pill);
}

.photo {
  display: block;
  width: 100%;
  height: 100%;
  user-select: none;
}

.label {
  position: absolute;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0 0.15em;
  margin: 0;
  border: none;
  border-radius: 0.2em;
  background: rgba(246, 250, 248, 0.94);
  color: #16201d;
  font-family: var(--font-body);
  font-weight: 600;
  line-height: 1.15;
  text-align: center;
  overflow: hidden;
  cursor: pointer;
  transform-origin: center;
  box-shadow: 0 0 0 0.5px rgba(0, 0, 0, 0.12);
  -webkit-tap-highlight-color: transparent;
}

.label span {
  overflow-wrap: anywhere;
  word-break: keep-all;
}

.label.active {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
</style>
