<script setup>
import { useBackLayer } from '../composables/useBackNavigation'
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { labelFor, flagImageUrl } from '../constants/languages'
import { foodTypeInfo } from '../constants/foodTypes'
import { CURRENCIES, formatMoney, getRate } from '../lib/currency'
import { showText } from '../composables/useShow'
import TappableText from './TappableText.vue'
import CautionNote from './CautionNote.vue'

const props = defineProps({
  // The whole useImageTranslate() composable, same pattern as how views
  // receive the shared translate state (t) elsewhere in the app.
  img: { type: Object, required: true },
})

// --- Search, across the original and translated text alike ---
const searchQuery = ref('')

function matchesDish(dish, query) {
  if (!query) return true
  const text = `${dish.original_name} ${dish.description} ${dish.translated_name} ${dish.dietary_tag}`
  return text.toLowerCase().includes(query)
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
  const groups = new Map()

  for (const dish of props.img.dishes.value) {
    if (!matchesDish(dish, query)) continue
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

  return names.map((name) => ({ id: name, title: name, dishes: groups.get(name) }))
})

const noResults = computed(() => props.img.dishes.value.length > 0 && sections.value.length === 0)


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

// --- Header: where (as judged from the photo), languages, dish count ---
const originLabel = computed(() => props.img.country.value || labelFor(props.img.detectedLang.value) || 'Menu')
const totalLabel = computed(() => {
  const n = props.img.dishes.value.length
  const menus = props.img.scannedMenuCount.value
  return `${n} ${n === 1 ? 'dish' : 'dishes'}${menus > 1 ? ` · ${menus} menus` : ''}`
})

// --- Prices: as printed, plus roughly what that is at home. Converted
// here rather than on the server, so changing the home currency updates
// every price at once without rescanning. ---
const rates = ref({}) // menu currency code -> rate into home currency
watch(
  () => [props.img.homeCurrency.value, [...new Set(props.img.dishes.value.map((d) => d.currency_code).filter(Boolean))].join()],
  async ([home, codes]) => {
    const next = {}
    if (home && codes) {
      await Promise.all(codes.split(',').map(async (code) => {
        next[code] = await getRate(code, home)
      }))
    }
    rates.value = next
  },
  { immediate: true },
)

function priceLabel(item, quantity = 1) {
  if (item.amount != null && item.currency_code) return formatMoney(item.amount * quantity, item.currency_code)
  if (!item.price) return ''
  return quantity === 1 ? `${item.currency || ''}${item.price}` : `${item.currency || ''}${(parseFloat(item.price) * quantity).toFixed(2)}`
}

// One printed size of a dish, in the shape priceLabel()/homePrice() take.
function sizePrice(dish, option) {
  return { price: option.price, amount: option.amount, currency: dish.currency, currency_code: dish.currency_code }
}

// --- Sets. Only what the menu prints, or what the user answered; the two
// are labelled differently. set_answer lives on the dish, in memory only. ---
function setLabel(dish) {
  if (dish.is_set === true) return 'Set'
  if (dish.is_set === false) return 'Not a set'
  return { yes: 'Set (your answer)', no: 'Not a set (your answer)', unsure: 'Set: not stated' }[dish.set_answer] || ''
}

function askIfSet(dish) {
  return dish.is_set == null && !dish.set_answer && Boolean(dish.set_words?.length || dish.set_items?.length)
}

function isSet(dish) {
  return dish.is_set === true || dish.set_answer === 'yes'
}

function quantityLabel(quantity) {
  return /^\d+$/.test(quantity) ? `× ${quantity}` : quantity
}

function isOrdered(dish) {
  const options = dish.price_options?.length ? dish.price_options : [null]
  return options.some((option) => props.img.cartQuantityFor(dish, option) > 0)
}

// The size part of an order line. A size the menu doesn't name is told
// apart by its price.
function sizeSuffix(item, label) {
  if (item.size_label == null) return ''
  return ` (${label || priceLabel(item)})`
}

const anySetInfo = computed(() => props.img.dishes.value.some((d) => setLabel(d) || askIfSet(d)))

function homePrice(item, quantity = 1) {
  const home = props.img.homeCurrency.value
  const rate = rates.value[item.currency_code]
  if (!home || item.amount == null || rate == null || item.currency_code === home) return ''
  return `≈ ${formatMoney(item.amount * quantity * rate, home)}`
}

const currencyOptions = computed(() => {
  const home = props.img.homeCurrency.value
  return home && !CURRENCIES.includes(home) ? [home, ...CURRENCIES] : CURRENCIES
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
    const amount = item.amount ?? parseFloat(item.price)
    if (amount == null || Number.isNaN(amount)) continue
    const code = item.currency_code || item.currency || ''
    totals.set(code, (totals.get(code) || 0) + amount * item.quantity)
  }
  return [...totals.entries()].map(([code, total]) => {
    const priced = { amount: total, currency_code: /^[A-Z]{3}$/.test(code) ? code : null, price: total.toFixed(2), currency: code }
    return { code, label: priceLabel(priced), home: homePrice(priced) }
  })
})

// The order, big and in the menu's own language, for the staff.
function showOrderToStaff() {
  // Non-breaking spaces keep "× 2" on the same line as its dish.
  const lines = props.img.cart.value.map((i) => `${i.original_name}${sizeSuffix(i, i.size_label)} × ${i.quantity}`)
  const mine = props.img.cart.value.map((i) => `${i.translated_name}${sizeSuffix(i, i.translated_size_label)} × ${i.quantity}`)
  showText(lines.join('\n'), props.img.detectedLang.value, mine.join(' · '))
}

</script>

<template>
  <div class="menu-results">
    <!-- Where and what: country judged from the photo, languages, count,
         and the currency prices are converted into. -->
    <div class="menu-head">
      <div
        class="flag"
        role="img"
        :aria-label="`Flag: ${originLabel}`"
        :style="flagImageUrl(img.detectedLang.value) ? { backgroundImage: `url(${flagImageUrl(img.detectedLang.value)})` } : {}"
      ></div>
      <div class="head-text">
        <p class="head-title">{{ originLabel }} <span class="head-count">· {{ totalLabel }}</span></p>
        <p class="head-sub">
          {{ labelFor(img.detectedLang.value) || 'Detecting…' }} → {{ labelFor(img.targetLang.value) }}
        </p>
      </div>
      <label class="currency-pick" title="Show prices converted into">
        <span class="currency-label">Prices in</span>
        <select v-model="img.homeCurrency.value" aria-label="Convert prices into">
          <option value="">As printed</option>
          <option v-for="c in currencyOptions" :key="c" :value="c">≈ {{ c }}</option>
        </select>
      </label>
    </div>

    <label class="search-box">
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" />
      </svg>
      <input v-model="searchQuery" type="search" placeholder="Search dishes" />
    </label>

    <!-- Sticky course pills, highlighted by scroll position -->
    <nav v-if="sections.length > 1" class="pill-nav" aria-label="Menu sections">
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

    <CautionNote
      v-if="img.dishes.value.some((d) => d.dietary_tag)"
      class="menu-caution"
      text="Diet and allergy tags are AI guesses from the menu text. If you have an allergy, ask the staff."
    />

    <p v-if="anySetInfo" class="set-note">No set label means the menu doesn’t say.</p>

    <p v-if="noResults" class="no-results">No dishes match “{{ searchQuery }}”.</p>

    <section v-for="sec in sections" :key="sec.id" :ref="(el) => setSectionRef(sec.id, el)" class="dish-section">
      <h3 class="section-title">{{ sec.title }}</h3>

      <ul class="dish-list">
        <li v-for="(dish, i) in sec.dishes" :key="`${dish.original_name}-${i}`" class="dish" :class="{ ordered: isOrdered(dish) }">
          <div class="thumb">
            <img v-if="dish.photo_url" :src="dish.photo_url" :alt="dish.translated_name" />
            <span v-else :title="foodTypeInfo(dish.food_type, img.targetLang.value).label">{{ foodTypeInfo(dish.food_type, img.targetLang.value).emoji }}</span>
          </div>

          <div class="dish-main">
            <p class="dish-name" :class="{ failed: dish.translation_failed }">
              {{ dish.translated_name }}
              <span v-if="dish.translation_failed" class="failed-badge" title="Translation unavailable right now">⚠</span>
            </p>
            <p class="dish-original"><TappableText :text="dish.original_name" :lang="img.detectedLang.value || 'auto'" inline /></p>
            <p v-if="dish.description" class="dish-description"><TappableText :text="dish.description" :lang="img.detectedLang.value || 'auto'" inline /></p>
            <div v-if="setLabel(dish) || dish.dietary_tag" class="dish-tags">
              <span v-if="setLabel(dish)" class="set-tag" :class="{ on: isSet(dish) }">{{ setLabel(dish) }}</span>
              <button v-if="dish.set_answer" class="set-change" @click="dish.set_answer = ''">Change</button>
              <span v-if="dish.dietary_tag" class="dietary-tag">{{ dish.dietary_tag }}</span>
            </div>

            <div v-if="dish.set_items?.length" class="set-includes">
              <span class="set-includes-label">Includes</span>
              <ul>
                <li v-for="(item, k) in dish.set_items" :key="k">
                  {{ item.translated_name }}
                  <TappableText v-if="item.original_name !== item.translated_name" class="printed" :text="item.original_name" :lang="img.detectedLang.value || 'auto'" inline />
                  {{ quantityLabel(item.quantity) }}
                </li>
              </ul>
            </div>
            <p v-else-if="isSet(dish)" class="set-includes-label">Includes: not stated</p>

            <div v-if="askIfSet(dish)" class="set-ask" role="group" :aria-label="`Is ${dish.translated_name} a set meal?`">
              <p>Is this a set meal<template v-if="dish.set_words?.length"> ({{ dish.set_words.join(', ') }})</template>?</p>
              <div class="set-ask-row">
                <button @click="dish.set_answer = 'yes'">Yes</button>
                <button @click="dish.set_answer = 'no'">No</button>
                <button @click="dish.set_answer = 'unsure'">Not sure</button>
              </div>
            </div>
          </div>

          <div v-if="!dish.price_options?.length" class="dish-side">
            <p v-if="priceLabel(dish)" class="price">{{ priceLabel(dish) }}</p>
            <p v-if="homePrice(dish)" class="price-home">{{ homePrice(dish) }}</p>
          </div>

          <div v-if="!dish.price_options?.length" class="dish-act">
            <button
              v-if="img.cartQuantityFor(dish) === 0"
              class="add-btn"
              @click="img.addToCart(dish)"
              :aria-label="`Add ${dish.translated_name} to order`"
            >
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14" /></svg>
            </button>
            <div v-else class="qty-stepper">
              <button @click="img.removeFromCart(dish)" aria-label="Remove one">−</button>
              <span>{{ img.cartQuantityFor(dish) }}</span>
              <button @click="img.addToCart(dish)" aria-label="Add one more">+</button>
            </div>
          </div>

          <!-- Several sizes: each has its own price and add button -->
          <ul v-else class="sizes" aria-label="Sizes and prices">
            <li v-for="(option, k) in dish.price_options" :key="k">
              <span class="size-name">
                <template v-if="option.label">
                  {{ option.translated_label || option.label }}
                  <span v-if="option.translated_label && option.translated_label !== option.label" class="printed">{{ option.label }}</span>
                </template>
                <template v-else>Size not stated</template>
              </span>
              <span class="size-price">
                <span class="price">{{ priceLabel(sizePrice(dish, option)) }}</span>
                <span v-if="homePrice(sizePrice(dish, option))" class="price-home">{{ homePrice(sizePrice(dish, option)) }}</span>
              </span>
              <button
                v-if="img.cartQuantityFor(dish, option) === 0"
                class="size-add"
                @click="img.addToCart(dish, option)"
                :aria-label="`Add ${dish.translated_name}${sizeSuffix({ ...sizePrice(dish, option), size_label: option.label }, option.translated_label)} to order`"
              >
                <span class="add-btn"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14" /></svg></span>
              </button>
              <div v-else class="qty-stepper">
                <button @click="img.removeFromCart(dish, option)" aria-label="Remove one">−</button>
                <span>{{ img.cartQuantityFor(dish, option) }}</span>
                <button @click="img.addToCart(dish, option)" aria-label="Add one more">+</button>
              </div>
            </li>
          </ul>
        </li>
      </ul>
    </section>

    <div class="scroll-end">
      <button class="new-session-btn" @click="confirmStartNewSession">Start new session</button>
    </div>

    <!-- Order bar: appears once something is added -->
    <Transition name="rise">
      <button v-if="cartTotalItems" class="order-bar" @click="cartOpen = true">
        <span class="order-count">{{ cartTotalItems }}</span>
        <span class="order-label">View order</span>
        <span class="order-total">{{ cartTotals.map((t) => t.label).join(' + ') }}</span>
      </button>
    </Transition>

    <!-- Order sheet: a collated list to show the staff, no checkout -->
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
          <ul class="cart-list">
            <li v-for="item in img.cart.value" :key="item.key" class="cart-item">
              <div class="cart-item-text">
                <p class="cart-item-primary">{{ item.translated_name }}{{ sizeSuffix(item, item.translated_size_label) }}</p>
                <p class="cart-item-secondary">{{ item.original_name }}{{ sizeSuffix(item, item.size_label) }}</p>
              </div>
              <div class="cart-item-right">
                <span class="cart-item-price">{{ priceLabel(item, item.quantity) }}</span>
                <div class="qty-stepper">
                  <button @click="img.removeFromCart(item)" aria-label="Remove one">−</button>
                  <span>{{ item.quantity }}</span>
                  <button @click="img.addToCart(item)" aria-label="Add one more">+</button>
                </div>
              </div>
            </li>
          </ul>

          <div class="cart-totals">
            <p v-for="t in cartTotals" :key="t.code" class="cart-total-line">
              Total <strong>{{ t.label }}</strong>
              <span v-if="t.home" class="cart-total-home">{{ t.home }}</span>
            </p>
          </div>

          <button class="show-staff" @click="showOrderToStaff">Show order to staff</button>
          <button class="cart-clear" @click="img.clearCart()">Clear order</button>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.menu-results {
  display: flex;
  flex-direction: column;
  gap: 12px;
  /* Page scroll, like every other view -- see the scrollspy note above. */
}

.menu-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.flag {
  flex-shrink: 0;
  width: 40px;
  height: 40px;
  border-radius: 999px;
  background-color: var(--pill);
  background-size: cover;
  background-position: center;
  box-shadow: 0 0 0 2px var(--accent-glow);
}

.head-text {
  flex: 1;
  min-width: 0;
}

.head-title {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 700;
  margin: 0;
  line-height: 1.2;
}

.head-count {
  font-family: var(--font-body);
  font-size: 13px;
  font-weight: 500;
  color: var(--text-muted);
}

.head-sub {
  font-size: 12.5px;
  color: var(--text-muted);
  margin: 2px 0 0;
}

.currency-pick {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}

.currency-label {
  font-size: 10.5px;
  color: var(--text-placeholder);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.currency-pick select {
  background: var(--pill);
  color: var(--accent);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 5px 10px;
  font-size: 13px;
  font-weight: 600;
  font-family: var(--font-body);
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 42px;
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

.pill-nav {
  position: sticky;
  top: 0;
  z-index: 2;
  background: var(--bg);
  margin: 0 -20px;
  padding: 8px 20px;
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
  height: 34px;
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

.section-title {
  font-family: var(--font-display);
  font-size: 13px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-muted);
  margin: 6px 0 4px;
}

.dish-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.dish {
  display: flex;
  flex-wrap: wrap; /* sizes take a full row of their own */
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
}

.dish:last-child {
  border-bottom: none;
}

.thumb {
  flex-shrink: 0;
  width: 48px;
  height: 48px;
  border-radius: 12px;
  background: var(--pill);
  display: grid;
  place-items: center;
  font-size: 24px;
  overflow: hidden;
}

.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.dish-main {
  flex: 1;
  min-width: 0;
}

.dish-name {
  font-size: 15.5px;
  font-weight: 650;
  line-height: 1.3;
  margin: 0;
}

.dish-name.failed {
  color: var(--text-muted);
  font-style: italic;
  font-weight: 500;
}

.failed-badge {
  font-size: 11px;
  margin-left: 2px;
}

.dish-original {
  font-size: 13px;
  color: var(--text-muted);
  margin: 2px 0 0;
}

.dish-description {
  font-size: 12.5px;
  color: var(--text-placeholder);
  margin: 4px 0 0;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.dish-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
}

.set-tag {
  font-size: 11px;
  font-weight: 700;
  padding: 1px 8px;
  border-radius: 999px;
  border: 1px solid var(--border);
  color: var(--text-muted);
}

.set-tag.on {
  border-color: var(--accent);
  color: var(--accent);
}

.set-change {
  min-width: 44px;
  min-height: 44px;
  border: none;
  background: none;
  color: var(--text-muted);
  font-size: 12px;
  text-decoration: underline;
  cursor: pointer;
}

.set-note {
  font-size: 12px;
  color: var(--text-muted);
  margin: 0;
}

.set-includes {
  margin-top: 6px;
  font-size: 13px;
  line-height: 1.45;
}

.set-includes ul {
  margin: 0;
  padding-left: 18px;
}

.set-includes-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
  margin: 6px 0 0;
}

.printed {
  font-size: 12.5px;
  color: var(--text-muted);
}

.set-ask {
  margin-top: 8px;
}

.set-ask p {
  font-size: 13px;
  font-weight: 600;
  margin: 0 0 6px;
}

.set-ask-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.set-ask-row button {
  min-width: 44px;
  min-height: 44px;
  padding: 0 12px;
  border-radius: 12px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  font-family: var(--font-body);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.sizes {
  flex: 1 0 100%;
  list-style: none;
  margin: 0;
  padding: 0;
}

.sizes li {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  min-height: 52px;
  padding: 3px 0;
  border-top: 1px solid var(--border);
  font-size: 13.5px;
}

.size-name {
  flex: 1;
  min-width: 0;
}

.size-add {
  flex-shrink: 0;
  width: 44px;
  height: 44px;
  padding: 0;
  border: none;
  background: none;
  display: grid;
  place-items: center;
  cursor: pointer;
}

.sizes .qty-stepper {
  flex-direction: row;
  flex-shrink: 0;
  padding: 0;
}

.sizes .qty-stepper button {
  width: 44px;
  height: 44px;
}

.size-price {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}

.dietary-tag {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--pill);
  color: var(--text-muted);
}

.dish-side {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  min-width: 64px;
}

.price {
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
  margin: 0;
  white-space: nowrap;
}

.price-home {
  font-size: 12px;
  color: var(--accent);
  margin: 0;
  white-space: nowrap;
}

.dish-act {
  flex-shrink: 0;
  align-self: center;
  display: flex;
  justify-content: flex-end;
}

.add-btn {
  width: 32px;
  height: 32px;
  border-radius: 999px;
  border: 1.5px solid var(--accent);
  background: none;
  color: var(--accent);
  display: grid;
  place-items: center;
  cursor: pointer;
}

.qty-stepper {
  display: flex;
  flex-direction: column-reverse;
  align-items: center;
  gap: 4px;
  background: var(--accent);
  color: var(--accent-text);
  border-radius: 999px;
  padding: 2px;
  font-size: 13px;
  font-weight: 700;
}

.qty-stepper span {
  min-width: 14px;
  text-align: center;
}

.qty-stepper button {
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 999px;
  background: none;
  color: inherit;
  font-size: 16px;
  cursor: pointer;
  display: grid;
  place-items: center;
}

.dish.ordered .dish-name {
  color: var(--accent);
}

.scroll-end {
  display: flex;
  justify-content: center;
  padding: 12px 0 76px; /* room for the order bar */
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

.order-bar {
  position: fixed;
  left: 50%;
  transform: translateX(-50%);
  bottom: calc(var(--tabbar-h, 0px) + 12px);
  z-index: 9;
  width: min(calc(100% - 32px), 448px);
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  border: none;
  border-radius: 16px;
  background: var(--accent);
  color: var(--accent-text);
  font-family: var(--font-body);
  font-size: 15px;
  font-weight: 700;
  cursor: pointer;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
}

.order-count {
  min-width: 24px;
  height: 24px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.16);
  display: grid;
  place-items: center;
  font-size: 13px;
}

.order-label {
  flex: 1;
  text-align: left;
}

.rise-enter-active,
.rise-leave-active {
  transition: transform 0.2s ease, opacity 0.2s ease;
}

.rise-enter-from,
.rise-leave-to {
  opacity: 0;
  transform: translate(-50%, 16px);
}

.cart-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: flex-end;
  justify-content: center;
  z-index: 20;
}

.cart-panel {
  width: 100%;
  max-width: 520px;
  max-height: 78vh;
  background: var(--bg);
  border-radius: 20px 20px 0 0;
  padding: 18px 18px calc(20px + env(safe-area-inset-bottom));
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

.cart-list {
  list-style: none;
  margin: 10px 0;
  padding: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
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
  font-size: 14.5px;
  font-weight: 600;
  margin: 0;
}

.cart-item-secondary {
  font-size: 12.5px;
  color: var(--text-muted);
  margin: 1px 0 0;
}

.cart-item-right {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
}

.cart-item-right .qty-stepper {
  flex-direction: row;
}

.cart-item-price {
  font-size: 13.5px;
  font-weight: 700;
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
  font-size: 16px;
  margin-left: 4px;
}

.cart-total-home {
  display: block;
  font-size: 12.5px;
  color: var(--accent);
}

.show-staff {
  margin-top: 12px;
  background: var(--accent);
  color: var(--accent-text);
  border: none;
  border-radius: 14px;
  padding: 14px;
  font-size: 15.5px;
  font-weight: 700;
  font-family: var(--font-display);
  cursor: pointer;
}

.cart-clear {
  margin-top: 6px;
  align-self: center;
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: 12.5px;
  text-decoration: underline;
  cursor: pointer;
}
.menu-caution {
  margin: 4px 0 10px;
}
</style>
