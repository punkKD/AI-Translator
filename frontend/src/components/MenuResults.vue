<script setup>
import { useBackLayer } from '../composables/useBackNavigation'
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { labelFor, flagImageUrl } from '../constants/languages'
import { foodTypeInfo } from '../constants/foodTypes'

const props = defineProps({
  // The whole useImageTranslate() composable, same pattern as how views
  // receive the shared translate state (t) elsewhere in the app.
  img: { type: Object, required: true },
})

// --- Search: a free-text query plus a 3-way scope (both / source / target) ---
const searchQuery = ref('')
const searchScope = ref('all') // 'all' | 'src' | 'tgt'

const scopeMeta = {
  all: { label: 'Both', placeholder: 'Search original or translated' },
  src: { label: 'Original', placeholder: 'Search original text only' },
  tgt: { label: 'Translated', placeholder: 'Search translated text only' },
}

function cycleScope() {
  const order = ['all', 'src', 'tgt']
  searchScope.value = order[(order.indexOf(searchScope.value) + 1) % 3]
}

function matchesDish(dish, query, scope) {
  if (!query) return true
  const src = `${dish.original_name} ${dish.description}`.toLowerCase()
  const tgt = `${dish.translated_name} ${dish.dietary_tag}`.toLowerCase()
  if (scope === 'src') return src.includes(query)
  if (scope === 'tgt') return tgt.includes(query)
  return src.includes(query) || tgt.includes(query)
}

// --- Grouping into course sections, in a sensible full-meal order.
// Groups by dish.course (a fixed, backend-normalized category), NOT the
// raw dish.section text -- a real bug found via actual use: many menus
// have no detected section headers at all, and grouping by the raw
// (often empty) section field meant every single dish on such a menu
// fell into one "Other" bucket regardless of what kind of dish it
// actually was. course is populated even when section is empty (see
// dishStore.py's normalize_course(), which falls back to classifying by
// the dish's own name/description when the section gives no signal). ---
const COURSE_ORDER = ['Appetizer', 'Soup', 'Salad', 'Main Course', 'Alcoholic Drinks', 'Drinks', 'Dessert', 'Sides','Others']

const sections = computed(() => {
  const query = searchQuery.value.trim().toLowerCase()
  const scope = searchScope.value
  const groups = new Map()

  for (const dish of props.img.dishes.value) {
    if (!matchesDish(dish, query, scope)) continue
    const name = dish.course || 'Others'
    if (!groups.has(name)) groups.set(name, [])
    groups.get(name).push(dish)
  }

  const names = [...groups.keys()].sort((a, b) => {
    const ai = COURSE_ORDER.indexOf(a)
    const bi = COURSE_ORDER.indexOf(b)
    const aRank = ai === -1 ? COURSE_ORDER.length : ai
    const bRank = bi === -1 ? COURSE_ORDER.length : bi
    return aRank - bRank
  })

  return names.map((name, i) => ({ id: name, title: name, dishes: groups.get(name), tint: TINTS[i % TINTS.length] }))
})

const noResults = computed(() => props.img.dishes.value.length > 0 && sections.value.length === 0)

const TINTS = ['blue', 'green', 'purple', 'cyan', 'amber', 'rose', 'neutral']

// --- Scrollspy: highlight the pill matching whatever section is currently
// in view, adapted from a proven reference implementation. The "locked"
// window after clicking a pill exists specifically so the smooth-scroll
// animation doesn't fight with the spy() observer and flicker between
// pills mid-scroll.
//
// Uses the PAGE's own scroll (window), not an internal scroll container --
// unlike RealtimeView.vue (a deliberately fixed-height, internally-
// scrolling layout), ImageTranslateView.vue uses the same natural
// min-height:100dvh + page-scroll pattern as the rest of the app's views.
// An internal scroller here would have meant two competing scroll areas
// nested inside one page, which is exactly the kind of confusing
// double-scroll UX the rest of this app avoids. Tracking window scroll
// instead keeps this component consistent with everywhere else. ---
const pillRowEl = ref(null)
const sectionEls = {}
const pillEls = {}
const activeSection = ref(null)
let locked = false
let unlockTimer = null

function setSectionRef(id, el) {
  if (el) sectionEls[id] = el
}
function setPillRef(id, el) {
  if (el) pillEls[id] = el
}

function spy() {
  if (locked) {
    clearTimeout(unlockTimer)
    unlockTimer = setTimeout(() => { locked = false; spy() }, 140)
    return
  }
  const ids = sections.value.map((s) => s.id)
  if (!ids.length) return

  const scrollTop = window.scrollY
  const line = scrollTop + 60 + 12 // 60 ~= sticky pill-nav height
  let current = ids[0]
  for (const id of ids) {
    const el = sectionEls[id]
    if (el && el.getBoundingClientRect().top + scrollTop <= line) current = id
  }
  const lastId = ids[ids.length - 1]
  const lastEl = sectionEls[lastId]
  if (lastEl) {
    const lastTop = lastEl.getBoundingClientRect().top + scrollTop
    if (scrollTop + window.innerHeight >= lastTop + lastEl.offsetHeight + 400 - 4) current = lastId
  }
  if (current !== activeSection.value) activeSection.value = current
}

function goTo(id) {
  const el = sectionEls[id]
  activeSection.value = id
  if (!el) return
  locked = true
  clearTimeout(unlockTimer)
  unlockTimer = setTimeout(() => { locked = false }, 900)
  const top = el.getBoundingClientRect().top + window.scrollY - 60
  window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' })
}

onMounted(() => {
  window.addEventListener('scroll', spy, { passive: true })
})
onUnmounted(() => {
  window.removeEventListener('scroll', spy)
})

// Keep the active pill scrolled into view within its own row, same as the
// section content scrolling into view within the page.
watch(activeSection, (id) => {
  nextTick(() => {
    const pill = pillEls[id]
    const row = pillRowEl.value
    if (pill && row) {
      row.scrollTo({ left: Math.max(0, pill.offsetLeft - (row.clientWidth - pill.offsetWidth) / 2), behavior: 'smooth' })
    }
  })
})

watch(sections, (list) => {
  if (!list.some((s) => s.id === activeSection.value)) {
    activeSection.value = list[0]?.id ?? null
  }
})

// --- Hero: flag + detected/target language, and an origin label that
// prefers whatever country the user actually typed in, falling back to
// the detected source language's representative country when they didn't. ---
const originLabel = computed(() => props.img.country.value || labelFor(props.img.detectedLang.value) || 'Unknown')
const totalLabel = computed(() => {
  const n = props.img.dishes.value.length
  const menus = props.img.scannedMenuCount.value
  return `${n} ${n === 1 ? 'dish' : 'dishes'} translated from ${menus} scanned ${menus === 1 ? 'menu' : 'menus'}`
})

function confirmStartNewSession() {
  if (confirm('Start a new session? This clears what\'s shown here and your order, but everything you\'ve scanned stays saved permanently and stays browsable in the full archive.')) {
    props.img.startNewSession()
  }
}

// --- Cart panel ---
const cartOpen = ref(false)
// Device Back closes the cart sheet.
useBackLayer(() => cartOpen.value, () => { cartOpen.value = false })
const cartTotalItems = computed(() => props.img.cart.value.reduce((sum, item) => sum + item.quantity, 0))

// Grouped by currency rather than assumed single-currency -- a session
// can accumulate dishes from more than one scanned menu, and those could
// be priced in different currencies. Skips any item with an unparseable
// price rather than corrupting the whole total with NaN.
const cartTotals = computed(() => {
  const totals = new Map()
  for (const item of props.img.cart.value) {
    const amount = parseFloat(item.price)
    if (Number.isNaN(amount)) continue
    const currency = item.currency || ''
    totals.set(currency, (totals.get(currency) || 0) + amount * item.quantity)
  }
  return [...totals.entries()].map(([currency, total]) => ({ currency, total }))
})

// "Show original" toggle: for showing the waiter, the menu's OWN
// language is what actually matters to them, not the translation -- this
// swaps which name is styled as the prominent one in the cart list.
const emphasizeOriginal = ref(false)
</script>

<template>
  <div class="menu-results">
    <!-- Search bar -->
    <div class="search-row">
      <label class="search-box">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" />
        </svg>
        <input v-model="searchQuery" type="search" :placeholder="scopeMeta[searchScope].placeholder" />
      </label>
      <button class="scope-btn" @click="cycleScope" :aria-label="`Search scope: ${scopeMeta[searchScope].label}`">
        {{ scopeMeta[searchScope].label }}
      </button>
      <button class="cart-btn" @click="cartOpen = true" aria-label="Open order list">
        <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="9" cy="21" r="1" /><circle cx="20" cy="21" r="1" />
          <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6" />
        </svg>
        <span v-if="cartTotalItems" class="cart-badge">{{ cartTotalItems }}</span>
      </button>
    </div>

    <!-- Hero: origin flag + language pair -->
    <div class="hero">
      <div class="hero-text">
        <p class="hero-country">{{ originLabel }}</p>
        <p class="hero-sub">Translating in</p>
        <div class="hero-langs">
          <span class="lang-pill src">{{ labelFor(img.detectedLang.value) || 'Detecting…' }}</span>
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
          <span class="lang-pill tgt">{{ labelFor(img.targetLang.value) }}</span>
        </div>
      </div>
      <div
        class="hero-flag"
        role="img"
        :aria-label="`Flag: ${originLabel}`"
        :style="flagImageUrl(img.detectedLang.value) ? { backgroundImage: `url(${flagImageUrl(img.detectedLang.value)})` } : {}"
      ></div>
    </div>
    <p class="total-label">{{ totalLabel }}</p>

    <!-- Sticky course-category pills, highlighted by scroll position -->
    <nav v-if="sections.length" class="pill-nav" aria-label="Menu sections">
      <div ref="pillRowEl" class="pill-row">
        <button
          v-for="sec in sections"
          :key="sec.id"
          :ref="(el) => setPillRef(sec.id, el)"
          class="pill"
          :class="{ on: sec.id === activeSection }"
          :aria-current="sec.id === activeSection"
          @click="goTo(sec.id)"
        >
          {{ sec.title }}
          <span class="pill-count">{{ sec.dishes.length }}</span>
        </button>
      </div>
    </nav>

    <p v-if="noResults" class="no-results">No scanned dishes match “{{ searchQuery }}”.</p>

    <div class="sections-scroll">
      <section v-for="sec in sections" :key="sec.id" :ref="(el) => setSectionRef(sec.id, el)" class="dish-section">
        <div class="section-heading">
          <h3>{{ sec.title }}</h3>
          <span class="section-count">{{ sec.dishes.length }} {{ sec.dishes.length === 1 ? 'dish' : 'dishes' }}</span>
        </div>

        <div class="dish-grid">
          <article v-for="(dish, i) in sec.dishes" :key="`${dish.original_name}-${i}`" class="dish-card">
            <div class="dish-tile" :class="`tint-${sec.tint}`">
              <img v-if="dish.photo_url" :src="dish.photo_url" :alt="dish.translated_name" class="dish-photo" />
              <template v-else>
                <span class="dish-tile-emoji">{{ foodTypeInfo(dish.food_type, img.targetLang.value).emoji }}</span>
                <span class="dish-tile-label">{{ foodTypeInfo(dish.food_type, img.targetLang.value).label }}</span>
              </template>

              <button
                v-if="img.cartQuantityFor(dish) === 0"
                class="add-btn"
                @click="img.addToCart(dish)"
                :aria-label="`Add ${dish.translated_name} to order`"
              >
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14" /></svg>
              </button>
              <div v-else class="qty-stepper">
                <button @click="img.removeFromCart(dish)" aria-label="Remove one">−</button>
                <span>{{ img.cartQuantityFor(dish) }}</span>
                <button @click="img.addToCart(dish)" aria-label="Add one more">+</button>
              </div>
            </div>

            <div class="dish-body">
              <div class="dish-top-row">
                <span v-if="dish.dietary_tag" class="dietary-tag">{{ dish.dietary_tag }}</span>
                <span class="dish-price">
                  <span class="price-detected">{{ dish.currency }}{{ dish.price }}</span>
                  <span v-if="dish.converted_price != null" class="dish-converted">≈ {{ img.homeCurrency.value }}{{ dish.converted_price.toFixed(2) }}</span>
                </span>
              </div>
              <p class="dish-translated" :class="{ 'dish-translated-failed': dish.translation_failed }">
                {{ dish.translated_name }}
                <span v-if="dish.translation_failed" class="failed-badge" title="Translation unavailable right now">⚠</span>
              </p>
              <p class="dish-original">{{ dish.original_name }}</p>
              <p v-if="dish.description" class="dish-description">{{ dish.description }}</p>
            </div>
          </article>
        </div>
      </section>

      <div class="scroll-end">
        End of scanned dishes
        <button class="new-session-btn" @click="confirmStartNewSession">Start new session</button>
      </div>
    </div>

    <!-- Cart panel: a collated list to show the waiter, no checkout -->
    <div v-if="cartOpen" class="cart-overlay" @click.self="cartOpen = false">
      <div class="cart-panel">
        <div class="cart-header">
          <h3>Your order</h3>
          <button class="cart-close" @click="cartOpen = false" aria-label="Close">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12" /></svg>
          </button>
        </div>

        <p v-if="!img.cart.value.length" class="cart-empty">Nothing added yet — tap + on any dish.</p>

        <template v-else>
          <button
            class="emphasize-toggle"
            :class="{ on: emphasizeOriginal }"
            @click="emphasizeOriginal = !emphasizeOriginal"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18l-6-6 6-6M3 12h18" /></svg>
            {{ emphasizeOriginal ? 'Showing original names (for the waiter)' : 'Show original names' }}
          </button>

          <ul class="cart-list">
            <li v-for="item in img.cart.value" :key="item.key" class="cart-item">
              <div class="cart-item-text">
                <p class="cart-item-primary" :class="{ 'cart-item-original-emphasis': emphasizeOriginal }">
                  {{ emphasizeOriginal ? item.original_name : item.translated_name }}
                </p>
                <p class="cart-item-secondary">
                  {{ emphasizeOriginal ? item.translated_name : item.original_name }}
                </p>
              </div>
              <div class="cart-item-right">
                <span class="cart-item-price">{{ item.currency }}{{ (parseFloat(item.price) * item.quantity).toFixed(2) }}</span>
                <div class="qty-stepper">
                  <button @click="img.removeFromCart(item)" aria-label="Remove one">−</button>
                  <span>{{ item.quantity }}</span>
                  <button @click="img.addToCart(item)" aria-label="Add one more">+</button>
                </div>
              </div>
            </li>
          </ul>

          <div class="cart-totals">
            <p v-for="t in cartTotals" :key="t.currency" class="cart-total-line">
              Total<span v-if="cartTotals.length > 1"> ({{ t.currency }})</span>: <strong>{{ t.currency }}{{ t.total.toFixed(2) }}</strong>
            </p>
          </div>
        </template>

        <button v-if="img.cart.value.length" class="cart-clear" @click="img.clearCart()">Clear order</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.menu-results {
  display: flex;
  flex-direction: column;
  /* Participates in the page's own natural scroll, same as everywhere
     else in this app -- not a fixed-height flex child needing min-height:0
     the way an internally-scrolling layout (like RealtimeView.vue) would. */
}

.search-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.search-box {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  height: 44px;
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface);
  color: var(--text-muted);
}

.search-box input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--text);
  font-size: 14px;
  font-family: var(--font-body);
}

.scope-btn {
  flex-shrink: 0;
  height: 44px;
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.cart-btn {
  position: relative;
  flex-shrink: 0;
  width: 44px;
  height: 44px;
  display: grid;
  place-items: center;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface);
  color: var(--text);
  cursor: pointer;
}

.cart-badge {
  position: absolute;
  top: -5px;
  right: -5px;
  background: var(--accent);
  color: var(--accent-text);
  font-size: 10px;
  font-weight: 700;
  min-width: 17px;
  height: 17px;
  border-radius: 999px;
  display: grid;
  place-items: center;
  padding: 0 3px;
}

.hero {
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 14px;
  background: var(--accent);
  color: var(--accent-text);
  border-radius: 18px;
  padding: 16px 18px;
}

.hero-text {
  flex: 1;
  min-width: 0;
}

.hero-country {
  font-family: var(--font-display);
  font-size: 22px;
  font-weight: 700;
  margin: 0;
  line-height: 1.1;
}

.hero-sub {
  font-size: 12.5px;
  opacity: 0.85;
  margin: 4px 0 0;
}

.hero-langs {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}

.lang-pill {
  font-size: 11.5px;
  font-weight: 600;
  padding: 4px 9px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.22);
}

.hero-flag {
  flex-shrink: 0;
  width: 64px;
  height: 64px;
  border-radius: 999px;
  background-color: rgba(255, 255, 255, 0.18);
  background-size: cover;
  background-position: center;
}

.total-label {
  font-size: 12px;
  color: var(--text-muted);
  margin: 8px 2px 0;
}

.pill-nav {
  position: sticky;
  top: 0;
  z-index: 2;
  background: var(--bg);
  margin-top: 10px;
  padding: 8px 0;
}

.pill-row {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  scrollbar-width: none;
}
.pill-row::-webkit-scrollbar {
  display: none;
}

.pill {
  flex-shrink: 0;
  height: 36px;
  padding: 0 14px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}

.pill.on {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-text);
}

.pill-count {
  font-size: 11px;
  opacity: 0.75;
}

.no-results {
  text-align: center;
  color: var(--text-muted);
  font-size: 13.5px;
  padding: 24px 0;
}

.sections-scroll {
  /* Participates in the page's own natural scroll -- see the scrollspy
     comment in <script setup> for why this isn't its own scroll container. */
}

.dish-section {
  padding: 14px 0 4px;
}

.section-heading {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 10px;
}

.section-heading h3 {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 700;
  margin: 0;
}

.section-count {
  font-size: 12px;
  color: var(--text-muted);
}

.dish-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.dish-card {
  border: 1px solid var(--border);
  border-radius: 16px;
  overflow: hidden;
  background: var(--surface);
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.dish-tile {
  position: relative;
  height: 92px;
  background: var(--tint-bg);
  color: var(--tint-icon);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
}

.dish-photo {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.dish-tile-emoji {
  font-size: 28px;
  line-height: 1;
}

.dish-tile-label {
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.02em;
  opacity: 0.85;
}

.add-btn {
  position: absolute;
  top: 6px;
  right: 6px;
  width: 28px;
  height: 28px;
  border-radius: 999px;
  border: 0;
  background: var(--surface);
  color: var(--accent);
  display: grid;
  place-items: center;
  cursor: pointer;
  box-shadow: 0 2px 5px rgba(0, 0, 0, 0.18);
}

.qty-stepper {
  position: absolute;
  top: 6px;
  right: 6px;
  display: flex;
  align-items: center;
  gap: 5px;
  background: var(--surface);
  border-radius: 999px;
  padding: 2px 6px;
  box-shadow: 0 2px 5px rgba(0, 0, 0, 0.18);
  font-size: 12px;
  font-weight: 600;
}

.qty-stepper button {
  width: 18px;
  height: 18px;
  border: none;
  background: none;
  color: var(--accent);
  font-size: 14px;
  cursor: pointer;
  display: grid;
  place-items: center;
}

.dish-body {
  padding: 9px 10px 11px;
  min-width: 0;
}

.dish-top-row {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 6px;
}

.dietary-tag {
  font-size: 10px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--pill);
  color: var(--text-muted);
  white-space: nowrap;
}

.dish-price {
  display: flex;
  align-items: baseline;
  gap: 5px;
  white-space: nowrap;
}

.price-detected {
  font-size: 13px;
  font-weight: 700;
  color: var(--accent);
}

.dish-converted {
  font-size: 10.5px;
  font-weight: 500;
  color: var(--text-muted);
}

.dish-translated {
  font-size: 14px;
  font-weight: 700;
  margin: 6px 0 0;
  line-height: 1.25;
}

.dish-translated-failed {
  color: var(--text-muted);
  font-style: italic;
  font-weight: 500;
}

.failed-badge {
  font-size: 11px;
  margin-left: 2px;
}

.dish-original {
  font-size: 11.5px;
  color: var(--text-muted);
  font-style: italic;
  margin: 2px 0 0;
}

.dish-description {
  font-size: 11px;
  color: var(--text-muted);
  margin: 4px 0 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.scroll-end {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  text-align: center;
  color: var(--text-placeholder);
  font-size: 12.5px;
  padding: 20px 0 32px;
}

.new-session-btn {
  background: none;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  padding: 8px 16px;
  cursor: pointer;
}

.cart-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: flex-end;
  z-index: 20;
}

.cart-panel {
  width: 100%;
  max-height: 70vh;
  background: var(--bg);
  border-radius: 20px 20px 0 0;
  padding: 18px 18px 24px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.cart-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.cart-header h3 {
  font-family: var(--font-display);
  font-size: 17px;
  margin: 0;
}

.cart-close {
  border: none;
  background: none;
  color: var(--text-muted);
  cursor: pointer;
  display: grid;
  place-items: center;
}

.cart-empty {
  color: var(--text-muted);
  font-size: 13.5px;
  padding: 20px 0;
}

.emphasize-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  align-self: flex-start;
  background: none;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  padding: 7px 12px;
  margin: 8px 0 4px;
  cursor: pointer;
}

.emphasize-toggle.on {
  background: var(--accent-glow);
  border-color: var(--accent);
  color: var(--accent);
}

.cart-list {
  list-style: none;
  margin: 10px 0;
  padding: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.cart-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}

.cart-item-text {
  min-width: 0;
}

.cart-item-primary {
  font-size: 14px;
  font-weight: 600;
  margin: 0;
}

.cart-item-original-emphasis {
  font-size: 16px;
  font-weight: 700;
}

.cart-item-secondary {
  font-size: 11.5px;
  color: var(--text-muted);
  font-style: italic;
  margin: 1px 0 0;
}

.cart-item-right {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
}

.cart-item-price {
  font-size: 13px;
  font-weight: 700;
  color: var(--accent);
  white-space: nowrap;
}

.cart-totals {
  border-top: 1px solid var(--border);
  margin-top: 4px;
  padding-top: 10px;
}

.cart-total-line {
  font-size: 14px;
  margin: 0;
  text-align: right;
}

.cart-total-line strong {
  color: var(--accent);
}

.cart-clear {
  margin-top: 8px;
  align-self: center;
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: 12.5px;
  text-decoration: underline;
  cursor: pointer;

}
</style>
