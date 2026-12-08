<script setup>
import { useBackLayer } from '../composables/useBackNavigation'
import { ref, computed, watch } from 'vue'
import { useImageTranslate } from '../composables/useImageTranslate'
import { TARGET_LANGUAGES } from '../constants/languages'
import MenuResults from '../components/MenuResults.vue'
import SettingSelect from '../components/SettingSelect.vue'
import PhotoOverlay from '../components/PhotoOverlay.vue'
import ResultTools from '../components/ResultTools.vue'
import TappableText from '../components/TappableText.vue'
import { useTravelMode, pinGeneral } from '../composables/useTravelMode'

const emit = defineEmits(['back', 'navigate'])

const img = useImageTranslate()
const { travel } = useTravelMode()
pinGeneral(img.context)
const cameraInput = ref(null)
const libraryInput = ref(null)
// Device Back steps out of a scan: from translated regions back to the
// region picker, then from the photo back to the capture screen.
useBackLayer(() => img.previewUrl.value, () => img.reset())
useBackLayer(() => img.regionResults.value.length > 0, () => img.reselectRegions())

// Translations painted over the photo once selected regions come back.
const overlayReady = computed(
  () => !img.isLoading.value && img.regionResults.value.length > 0 && img.naturalImageSize.value.width > 0,
)
const showOriginal = ref(false)
const fullScreen = ref(false)
const pickedIndex = ref(-1)
const picked = computed(() => img.regionResults.value.find((r) => r.regionIndex === pickedIndex.value) || null)
useBackLayer(() => fullScreen.value, () => (fullScreen.value = false))

watch(img.regionResults, () => {
  pickedIndex.value = -1
  showOriginal.value = false
  fullScreen.value = false
})

function pick(index) {
  pickedIndex.value = pickedIndex.value === index ? -1 : index
}

function pointsFor(region) {
  return region.vertices.map((v) => `${v.x},${v.y}`).join(' ')
}

function centroidFor(region) {
  const n = region.vertices.length || 1
  const sum = region.vertices.reduce((acc, v) => ({ x: acc.x + v.x, y: acc.y + v.y }), { x: 0, y: 0 })
  return { x: sum.x / n, y: sum.y / n }
}

function openCamera() {
  cameraInput.value?.click()
}

function openLibrary() {
  libraryInput.value?.click()
}

function onFileSelected(event) {
  const file = event.target.files?.[0]
  if (file) img.detectAndScan(file)
  event.target.value = '' // allow re-selecting the same file later
}

function onPreviewImgLoad(event) {
  img.naturalImageSize.value = { width: event.target.naturalWidth, height: event.target.naturalHeight }
}

// "What are you scanning?" -- a hint for the AI; Auto lets it decide.
const KINDS = [
  { value: 'General', label: 'Auto' },
  { value: 'menu', label: 'Menu' },
  { value: 'sign', label: 'Sign' },
  { value: 'restaurant', label: 'Shop front' },
  { value: 'landmark', label: 'Landmark' },
  { value: 'product', label: 'Product' },
  { value: 'document', label: 'Document' },
]

const categoryLabel = computed(() => {
  const labels = {
    menu: 'Menu', restaurant: 'Restaurant', landmark: 'Landmark', sign: 'Sign',
    product: 'Product', transit: 'Transit', document: 'Document', general: 'General',
  }
  return labels[img.category.value] || ''
})

// Same course ordering used elsewhere (MenuResults.vue, useMenuBrowser.js)
// for consistency -- results with no course info (shouldn't happen when
// is_menu was actually sent as true, but defensive regardless) group
// under Others rather than being dropped.
const COURSE_ORDER = ['Appetizer', 'Soup', 'Salad', 'Main Course', 'Alcoholic Drinks', 'Drinks', 'Dessert', 'Others']

const regionResultsBySection = computed(() => {
  const groups = new Map()
  for (const r of img.regionResults.value) {
    const course = r.course || 'Others'
    if (!groups.has(course)) groups.set(course, [])
    groups.get(course).push(r)
  }
  return [...groups.entries()]
    .sort((a, b) => {
      const ai = COURSE_ORDER.indexOf(a[0])
      const bi = COURSE_ORDER.indexOf(b[0])
      return (ai === -1 ? COURSE_ORDER.length : ai) - (bi === -1 ? COURSE_ORDER.length : bi)
    })
    .map(([course, items]) => ({ course, items }))
})
</script>

<template>
  <div class="view">
    <header class="view-header">
      <button class="back-btn" @click="emit('back')" aria-label="Back">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M19 12H5M12 19l-7-7 7-7" />
        </svg>
      </button>
      <h2 class="view-title">Scan</h2>
      <button class="menu-link-btn" @click="emit('navigate', 'menu')" aria-label="View scanned menu">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 6h16M4 12h16M4 18h16" />
        </svg>
      </button>
    </header>

    <div class="scroll">
      <!-- Two SEPARATE inputs, not one: "capture" forces camera-only on
           many mobile browsers, so a single input with it set can't also
           be used to pick an existing photo. Explicit buttons instead of
           relying on the OS picker's own (inconsistent) offer of both. -->
      <input
        ref="cameraInput"
        type="file"
        accept="image/*"
        capture="environment"
        class="hidden-input"
        @change="onFileSelected"
      />
      <input
        ref="libraryInput"
        type="file"
        accept="image/*"
        class="hidden-input"
        @change="onFileSelected"
      />

      <div v-if="!img.previewUrl.value" class="capture-choices">
        <button class="scan-btn" @click="openCamera">
          <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
            <circle cx="12" cy="13" r="4" />
          </svg>
          <span>Take a photo</span>
        </button>
        <button class="scan-btn" @click="openLibrary">
          <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="3" width="18" height="18" rx="2" />
            <circle cx="8.5" cy="8.5" r="1.5" />
            <path d="M21 15l-5-5L5 21" />
          </svg>
          <span>Choose existing photo</span>
        </button>
      </div>

      <!-- Options. Country and currency aren't asked: the photo's own
           script, prices and addresses tell the AI where it was taken,
           and prices convert into the phone's home currency. -->
      <div v-if="!img.previewUrl.value" class="options">
        <label class="field">
          <span class="field-label">Translate to</span>
          <select v-model="img.targetLang.value">
            <option v-for="lang in TARGET_LANGUAGES" :key="lang.code" :value="lang.code">{{ lang.label }}</option>
          </select>
        </label>
        <div class="field">
          <span class="field-label">What is it?</span>
          <div class="kind-chips" role="radiogroup" aria-label="What are you scanning">
            <button
              v-for="k in KINDS"
              :key="k.value"
              class="chip"
              :class="{ on: img.imageTypeHint.value === k.value }"
              role="radio"
              :aria-checked="img.imageTypeHint.value === k.value"
              @click="img.imageTypeHint.value = k.value"
            >{{ k.label }}</button>
          </div>
        </div>
        <label v-if="!travel" class="field">
          <span class="field-label">Setting</span>
          <SettingSelect v-model="img.context.value" />
        </label>
        <p class="options-note">Where it was taken and the menu's currency are worked out from the photo.</p>
      </div>

      <template v-else>
        <PhotoOverlay
          v-if="overlayReady"
          :src="img.previewUrl.value"
          :size="img.naturalImageSize.value"
          :regions="img.regions.value"
          :results="img.regionResults.value"
          :show-original="showOriginal"
          :active="pickedIndex"
          max-height="420px"
          @pick="pick"
        />
        <div v-if="overlayReady" class="overlay-bar">
          <div class="seg" role="group" aria-label="Show on photo">
            <button :class="{ on: !showOriginal }" @click="showOriginal = false">Translated</button>
            <button :class="{ on: showOriginal }" @click="showOriginal = true">Original</button>
          </div>
          <button class="bar-btn" @click="fullScreen = true" aria-label="Full screen">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
            </svg>
          </button>
          <button class="bar-btn" @click="img.reset()">New photo</button>
        </div>
        <p v-if="overlayReady && !picked" class="overlay-tip">Tap a label for the full text, Listen and Save.</p>
        <div v-if="overlayReady && picked" class="picked-card">
          <p class="general-text">
            <TappableText :text="picked.translated_text" :lang="img.targetLang.value" :lookup-lang="picked.source_lang" :context="img.context.value" inline />
          </p>
          <p class="general-original">
            <TappableText :text="picked.text" :lang="picked.source_lang || 'auto'" :context="img.context.value" inline />
          </p>
          <p v-if="picked.translator_notes" class="region-notes">{{ picked.translator_notes }}</p>
          <ResultTools
            :source="picked.text"
            :translated="picked.translated_text"
            :source-lang="picked.source_lang || img.detectedLang.value || 'en'"
            :target-lang="img.targetLang.value"
            :context="img.context.value"
          />
        </div>

        <div v-show="!overlayReady" class="preview-wrap">
          <img
            :src="img.previewUrl.value"
            alt=""
            class="preview"
            :class="{ compact: img.category.value === 'menu' && img.dishes.value.length && !img.isLoading.value }"
            @load="onPreviewImgLoad"
          />
          <svg
            v-if="img.awaitingRegionChoice.value && img.naturalImageSize.value.width"
            class="region-overlay"
            :viewBox="`0 0 ${img.naturalImageSize.value.width} ${img.naturalImageSize.value.height}`"
          >
            <polygon
              v-for="(region, i) in img.regions.value"
              :key="i"
              :points="pointsFor(region)"
              class="region-box"
              :class="{ selected: img.selectedRegionIndices.value.has(i) }"
              @click="img.toggleRegionSelection(i)"
            />
          </svg>
          <button class="retake-btn" @click="img.reset()">Scan another</button>
        </div>

        <div v-if="img.awaitingRegionChoice.value" class="region-picker-hint">
          <p>Tap sections to select them, then translate — squarish blocks are pre-selected already.</p>
          <div class="region-picker-actions">
            <button
              class="translate-selected-btn"
              :disabled="img.selectedRegionIndices.value.size === 0"
              @click="img.translateSelectedRegions()"
            >
              Translate selected ({{ img.selectedRegionIndices.value.size }})
            </button>
            <div class="picker-row">
              <button class="whole-photo-btn" @click="img.selectAllRegions()">Select all</button>
              <button class="whole-photo-btn" @click="img.useWholeImageInstead()">Whole photo as one</button>
            </div>
          </div>
        </div>

        <div v-if="img.isLoading.value" class="loading" role="status" aria-label="Analyzing image">
          <span class="dot"></span>
          <span class="dot"></span>
          <span class="dot"></span>
        </div>

        <p v-if="img.errorMessage.value" class="error" role="alert">{{ img.errorMessage.value }}</p>

        <!-- Results from a multi-region selection: grouped into sections
             when the pre-scan hint said "menu" (the only category signal
             available here, since /detect-regions never runs Cohere
             classification), otherwise a flat list with translator's
             notes shown -- notes are suppressed for a menu since dietary
             tags already carry the relevant context there. -->
        <template v-if="!img.isLoading.value && img.regionResults.value.length">
          <h4 v-if="overlayReady" class="region-section-title list-title">As a list</h4>
          <template v-if="img.imageTypeHint.value === 'menu'">
            <div v-for="group in regionResultsBySection" :key="group.course" class="region-section">
              <h4 class="region-section-title">{{ group.course }}</h4>
              <div v-for="r in group.items" :key="r.text" class="region-result-card">
                <p class="general-text">{{ r.translated_text }}</p>
                <p class="general-original"><TappableText :text="r.text" :lang="r.source_lang || 'auto'" inline /></p>
              </div>
            </div>
          </template>
          <template v-else>
            <div v-for="r in img.regionResults.value" :key="r.text" class="region-result-card">
              <p class="general-text">{{ r.translated_text }}</p>
              <p class="general-original"><TappableText :text="r.text" :lang="r.source_lang || 'auto'" :context="img.context.value" inline /></p>
              <p v-if="r.translator_notes" class="region-notes">{{ r.translator_notes }}</p>
            </div>
          </template>
          <button class="reselect-btn" @click="img.reselectRegions()">Select different sections</button>
        </template>

        <Teleport to="body">
          <Transition name="fade">
            <div v-if="fullScreen && overlayReady" class="fullscreen" role="dialog" aria-label="Translated photo">
              <div class="fs-stage">
                <PhotoOverlay
                  :src="img.previewUrl.value"
                  :size="img.naturalImageSize.value"
                  :regions="img.regions.value"
                  :results="img.regionResults.value"
                  :show-original="showOriginal"
                  :active="pickedIndex"
                  max-height="calc(100dvh - 96px)"
                  @pick="pick"
                />
              </div>
              <div class="fs-controls">
                <div class="seg" role="group" aria-label="Show on photo">
                  <button :class="{ on: !showOriginal }" @click="showOriginal = false">Translated</button>
                  <button :class="{ on: showOriginal }" @click="showOriginal = true">Original</button>
                </div>
                <button class="bar-btn" @click="fullScreen = false" aria-label="Close">✕</button>
              </div>
            </div>
          </Transition>
        </Teleport>

        <template v-if="!img.isLoading.value && !img.errorMessage.value && img.category.value && !img.regionResults.value.length">
          <p v-if="img.category.value !== 'menu'" class="category-badge">{{ categoryLabel }} · {{ Math.round(img.confidence.value * 100) }}% confident</p>

          <!-- Restaurant/landmark: matched place, or the "not found" tooltip -->
          <template v-if="img.category.value === 'restaurant' || img.category.value === 'landmark'">
            <div v-if="img.place.value?.found" class="place-card">
              <p class="place-name">{{ img.place.value.matched_name }}</p>
              <p class="place-address">{{ img.place.value.matched_address }}</p>
            </div>
            <div v-else-if="img.showNotFoundTooltip.value" class="tooltip">
              No matching location could be found for this image.
            </div>
            <p v-if="img.translatedText.value" class="translated-name">{{ img.translatedText.value }}</p>
          </template>

          <!-- Everything else (menu handled below, persistently): plain extracted + translated text -->
          <template v-else-if="img.category.value !== 'menu'">
            <p v-if="img.translatedText.value" class="general-text">{{ img.translatedText.value }}</p>
            <p v-if="img.extractedText.value" class="general-original">
              <TappableText :text="img.extractedText.value" :lang="img.detectedLang.value || 'auto'" :context="img.context.value" inline />
            </p>
          </template>
        </template>
      </template>

      <!-- Menu results, shown only when the CURRENT scan's detected (or
           user-selected) category is actually "menu" -- deliberately
           OUTSIDE the v-else block above so it persists visually across
           the loading/preview states of a menu scan, but gated on
           category too: without this, dishes left over from an earlier
           menu scan would keep showing even after scanning something
           completely different (a restaurant, a landmark) afterward,
           since dishes.value itself isn't cleared by a non-menu scan. -->
      <MenuResults v-if="img.category.value === 'menu' && img.dishes.value.length" :img="img" />
    </div>
  </div>
</template>

<style scoped>
.view {
  display: flex;
  flex-direction: column;
  min-height: calc(100dvh - var(--tabbar-h, 0px));
}

.view-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 16px 8px;
}

.view-title {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 600;
  margin: 0;
}

.back-btn,
.menu-link-btn {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 4px;
  display: grid;
  place-items: center;
}

.scroll {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 8px 20px 32px;
}

.options {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-top: 6px;
}

.kind-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.chip {
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text-muted);
  border-radius: 999px;
  padding: 7px 13px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.chip.on {
  background: var(--accent-glow);
  border-color: var(--accent);
  color: var(--accent);
  font-weight: 600;
}

.options-note {
  margin: 0;
  font-size: 12px;
  color: var(--text-placeholder);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.field-label {
  font-size: 12.5px;
  color: var(--text-muted);
}

.field select,
.field input {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
  background: var(--bg);
  color: var(--text);
  font-size: 14.5px;
  font-family: var(--font-body);
}

.hidden-input {
  display: none;
}

.capture-choices {
  display: flex;
  gap: 10px;
}

.scan-btn {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 28px 14px;
  border: 2px dashed var(--border);
  border-radius: 18px;
  background: none;
  color: var(--text-muted);
  cursor: pointer;
  font-size: 13.5px;
  text-align: center;
}

.preview-wrap {
  position: relative;
}

.preview {
  width: 100%;
  border-radius: 14px;
  max-height: 320px;
  /* contain, not cover: the region-picker overlay's coordinate math
     assumes the FULL image is visible with no cropping. object-fit:
     cover would crop parts of the image out while the SVG overlay still
     assumes the whole thing is shown, silently misaligning every tapped
     region's box from what's actually on screen. */
  object-fit: contain;
  background: var(--pill);
  display: block;
  transition: max-height 0.25s ease;
}

/* Once a menu is read, the dishes matter more than the photo. */
.preview.compact {
  max-height: 140px;
}

.region-overlay {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

.region-box {
  fill: var(--accent-glow);
  stroke: var(--accent);
  stroke-width: 2;
  stroke-dasharray: 4 3;
  cursor: pointer;
}
.region-box.selected {
  fill: var(--accent);
  fill-opacity: 0.35;
  stroke-width: 3;
  stroke-dasharray: none;
}
.region-box:active {
  fill: var(--accent);
  opacity: 0.5;
}

.region-picker-hint {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  text-align: center;
  padding: 4px 0;
}

.region-picker-hint p {
  font-size: 13.5px;
  color: var(--text-muted);
  margin: 0;
}

.picker-row {
  display: flex;
  gap: 8px;
  justify-content: center;
}

.overlay-bar {
  display: flex;
  align-items: center;
  gap: 8px;
}

.seg {
  display: flex;
  flex: 1;
  background: var(--pill);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 3px;
}

.seg button {
  flex: 1;
  background: none;
  border: none;
  border-radius: 999px;
  padding: 7px 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-muted);
  cursor: pointer;
}

.seg button.on {
  background: var(--accent);
  color: var(--accent-text);
}

.bar-btn {
  display: grid;
  place-items: center;
  min-width: 40px;
  height: 38px;
  padding: 0 12px;
  background: var(--pill);
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.overlay-tip {
  margin: -4px 0 0;
  font-size: 12.5px;
  color: var(--text-placeholder);
  text-align: center;
}

.picked-card {
  border: 1px solid var(--accent);
  border-radius: 14px;
  padding: 12px 14px;
  background: var(--surface);
}

.list-title {
  margin-top: 6px;
}

.fullscreen {
  position: fixed;
  inset: 0;
  z-index: 40;
  background: #0b0f0e;
  display: flex;
  flex-direction: column;
  padding: env(safe-area-inset-top) 10px calc(12px + env(safe-area-inset-bottom));
}

.fs-stage {
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}

.fs-stage > * {
  border-radius: 6px;
}

.fs-controls {
  display: flex;
  gap: 8px;
  padding-top: 10px;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.18s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

.region-picker-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.translate-selected-btn {
  background: var(--accent);
  color: var(--accent-text);
  border: none;
  border-radius: 999px;
  padding: 11px 18px;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
}
.translate-selected-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.region-section {
  margin-bottom: 14px;
}

.region-section-title {
  font-family: var(--font-display);
  font-size: 14px;
  font-weight: 700;
  margin: 0 0 8px;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

.region-result-card {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px 14px;
  margin-bottom: 8px;
}

.region-notes {
  font-size: 12.5px;
  color: var(--text-muted);
  margin: 8px 0 0;
  padding-top: 8px;
  border-top: 1px solid var(--border);
}

.reselect-btn {
  display: block;
  margin: 4px auto 0;
  background: none;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text);
  font-size: 12.5px;
  font-weight: 600;
  padding: 8px 16px;
  cursor: pointer;
}

.whole-photo-btn {
  background: none;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text);
  font-size: 12.5px;
  font-weight: 600;
  padding: 8px 16px;
  cursor: pointer;
}

.retake-btn {
  position: absolute;
  bottom: 10px;
  right: 10px;
  background: rgba(0, 0, 0, 0.6);
  color: #fff;
  border: none;
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 12.5px;
  cursor: pointer;
}

.loading {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
  height: 26px;
  padding: 14px 0;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  animation: pulse 1.1s ease-in-out infinite;
}
.dot:nth-child(2) { animation-delay: 0.15s; }
.dot:nth-child(3) { animation-delay: 0.3s; }

@keyframes pulse {
  0%, 80%, 100% { opacity: 0.25; transform: scale(0.85); }
  40% { opacity: 1; transform: scale(1); }
}

.error {
  color: #d0574a;
  font-size: 13.5px;
}

.category-badge {
  align-self: flex-start;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.03em;
  text-transform: uppercase;
  color: var(--text-muted);
  background: var(--pill);
  padding: 4px 10px;
  border-radius: 999px;
  margin: 0;
}

.place-card {
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px;
}

.place-name {
  font-weight: 600;
  font-size: 15px;
  margin: 0;
}

.place-address {
  font-size: 13px;
  color: var(--text-muted);
  margin: 4px 0 0;
}

.tooltip {
  font-size: 13.5px;
  color: var(--text-muted);
  background: var(--pill);
  border-radius: 10px;
  padding: 12px 14px;
}

.translated-name {
  font-size: 16px;
  font-weight: 600;
  margin: 0;
}

.general-text {
  font-size: 15px;
  margin: 0;
}

.general-original {
  font-size: 13px;
  color: var(--text-muted);
  margin: 6px 0 0;
}
</style>
