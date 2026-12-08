<script setup>
import { useBackLayer } from '../composables/useBackNavigation'
import { ref, computed, onMounted, watch } from 'vue'
import { useMenuBrowser } from '../composables/useMenuBrowser'
import CautionNote from '../components/CautionNote.vue'
import { LANGUAGES, labelFor, flagFor, countryFor } from '../constants/languages'

const emit = defineEmits(['back'])

const m = useMenuBrowser()
const showLangPicker = ref(false)
const showCart = ref(false)
// Device Back closes an open sheet instead of leaving the page.
useBackLayer(() => showLangPicker.value, () => { showLangPicker.value = false })
useBackLayer(() => showCart.value, () => { showCart.value = false })

onMounted(() => m.fetchDishes())
watch([m.sourceLang, m.targetLang], () => m.fetchDishes())

function confirmClearHistory() {
  if (confirm('Clear the entire dish history? This permanently removes every dish ever scanned, across every session and device -- not just what you\'re currently viewing. This cannot be undone.')) {
    m.clearHistory()
  }
}

const scopeLabel = computed(() => ({
  all: `${labelFor(m.sourceLang.value)} + ${labelFor(m.targetLang.value)}`,
  source: labelFor(m.sourceLang.value),
  target: labelFor(m.targetLang.value),
}[m.scope.value]))

const scopePlaceholder = computed(() => ({
  all: `Search in ${labelFor(m.sourceLang.value)} or ${labelFor(m.targetLang.value)}`,
  source: `Search in ${labelFor(m.sourceLang.value)} (source)`,
  target: `Search in ${labelFor(m.targetLang.value)} (translated)`,
}[m.scope.value]))

const totalLabel = computed(() => {
  const n = m.dishes.value.length
  return n === 1 ? '1 dish translated' : `${n} dishes translated`
})

function pickSourceLang(code) {
  m.sourceLang.value = code
  showLangPicker.value = false
}
</script>

<template>
  <div class="view">
    <header class="view-header">
      <button class="back-btn" @click="emit('back')" aria-label="Back">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M19 12H5M12 19l-7-7 7-7" />
        </svg>
      </button>
      <h2 class="view-title">Scanned menu</h2>
      <div class="header-spacer" aria-hidden="true"></div>
    </header>

    <div class="top-bar">
      <label class="search">
        <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" />
        </svg>
        <input v-model="m.query.value" type="search" :placeholder="scopePlaceholder" />
      </label>
      <button class="scope-btn" @click="m.cycleScope()" :aria-label="`Search scope: ${scopeLabel}`">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M7 7h11l-3-3M17 17H6l3 3" />
        </svg>
        <span>{{ scopeLabel }}</span>
      </button>
    </div>

    <div :ref="(el) => m.setScroller(el)" class="scroll" @scroll="m.spy()">
      <div class="origin-section">
        <div class="origin-heading">
          <h3>Translating in</h3>
          <button class="change-btn" @click="showLangPicker = true">Change</button>
        </div>
        <div class="origin-card">
          <div class="origin-body">
            <div class="origin-country">{{ countryFor(m.sourceLang.value) }}</div>
            <div class="origin-sub">Current location</div>
            <div class="origin-langs">
              <span class="lang-pill source">{{ labelFor(m.sourceLang.value) }}</span>
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
              <span class="lang-pill target">{{ labelFor(m.targetLang.value) }}</span>
            </div>
          </div>
          <div class="origin-flag">{{ flagFor(m.sourceLang.value) }}</div>
        </div>
        <p class="total-label">{{ totalLabel }}</p>
      </div>

      <nav v-if="m.sections.value.length" class="pill-nav">
        <div :ref="(el) => m.setPillRow(el)" class="pill-row">
          <button
            v-for="sec in m.sections.value"
            :key="sec.course"
            :ref="(el) => m.setPillEl(sec.course, el)"
            class="course-pill"
            :class="{ active: m.activeCourse.value === sec.course }"
            @click="m.goToCourse(sec.course)"
          >
            <span>{{ sec.course }}</span>
            <span class="pill-count">{{ sec.dishes.length }}</span>
          </button>
        </div>
      </nav>

      <p v-if="m.isLoading.value" class="status-text">Loading scanned dishes…</p>
      <p v-else-if="m.errorMessage.value" class="status-text error">{{ m.errorMessage.value }}</p>
      <div v-else-if="m.noResults.value" class="empty-state">
        <p class="empty-title">No scanned dishes match</p>
        <p class="empty-sub">Try the other language, or scan a new menu.</p>
      </div>
      <div v-else-if="!m.dishes.value.length" class="empty-state">
        <p class="empty-title">No dishes scanned yet</p>
        <p class="empty-sub">Scan a menu first, and it'll show up here.</p>
      </div>

      <CautionNote
        v-if="m.sections.value.some((sec) => sec.dishes.some((d) => d.dietary_tags?.length))"
        class="menu-caution"
        text="Diet and allergy tags are AI guesses from the menu text. If you have an allergy, ask the staff."
      />

      <section
        v-for="sec in m.sections.value"
        :key="sec.course"
        :ref="(el) => m.setSectionEl(sec.course, el)"
        class="course-section"
      >
        <div class="section-heading">
          <h3>{{ sec.course }}</h3>
          <span class="section-count">{{ sec.dishes.length }} {{ sec.dishes.length === 1 ? 'dish' : 'dishes' }}</span>
        </div>
        <div class="dish-grid">
          <article v-for="dish in sec.dishes" :key="dish.original_name + dish.source_lang" class="dish-card">
            <div class="dish-photo-wrap">
              <img v-if="dish.photo_url" :src="dish.photo_url" :alt="dish.translated_name" class="dish-photo" />
              <div v-else class="dish-photo-fallback">
                <span class="fallback-text">{{ dish.original_name }}</span>
                <span class="fallback-label">Scan photo</span>
              </div>
              <button
                class="cart-toggle"
                :class="{ active: m.isInCart(dish) }"
                @click="m.toggleCart(dish)"
                :aria-label="(m.isInCart(dish) ? 'Remove ' : 'Add ') + dish.translated_name + (m.isInCart(dish) ? ' from order' : ' to order')"
                :aria-pressed="m.isInCart(dish)"
              >
                <svg v-if="m.isInCart(dish)" viewBox="0 0 24 24" width="17" height="17" fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linejoin="round">
                  <path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z" />
                </svg>
                <svg v-else viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z" />
                </svg>
              </button>
            </div>
            <div class="dish-body">
              <div class="dish-top-row">
                <span v-if="dish.dietary_tags[0]" class="dietary-tag">{{ dish.dietary_tags[0] }}</span>
                <span v-else class="dietary-tag-spacer"></span>
              </div>
              <p class="dish-translated">{{ dish.translated_name }}</p>
              <p class="dish-original">{{ dish.original_name }}</p>
              <p v-if="dish.menu_source" class="dish-menu-source">
                <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M4 7V5a1 1 0 0 1 1-1h2M17 4h2a1 1 0 0 1 1 1v2M20 17v2a1 1 0 0 1-1 1h-2M7 20H5a1 1 0 0 1-1-1v-2M4 12h16" />
                </svg>
                <span>{{ dish.menu_source }}</span>
              </p>
            </div>
          </article>
        </div>
      </section>

      <div v-if="m.dishes.value.length" class="end-footer">
        End of scanned dishes
        <button class="clear-history-btn" @click="confirmClearHistory">Clear menu history</button>
      </div>
    </div>

    <button v-if="m.cartItems.value.length" class="cart-fab" @click="showCart = true">
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="9" cy="21" r="1" /><circle cx="20" cy="21" r="1" />
        <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6" />
      </svg>
      <span>My order · {{ m.cartItems.value.length }}</span>
    </button>

    <div v-if="showLangPicker" class="sheet-backdrop" @click.self="showLangPicker = false">
      <div class="sheet">
        <h3 class="sheet-title">Translating from</h3>
        <div class="lang-options">
          <button
            v-for="code in (m.availableSourceLangs.value.length ? m.availableSourceLangs.value : LANGUAGES.map(l => l.code))"
            :key="code"
            class="lang-option"
            :class="{ active: m.sourceLang.value === code }"
            @click="pickSourceLang(code)"
          >
            <span class="lang-option-flag">{{ flagFor(code) }}</span>
            <span>{{ labelFor(code) }}</span>
          </button>
        </div>
      </div>
    </div>

    <div v-if="showCart" class="sheet-backdrop" @click.self="showCart = false">
      <div class="sheet cart-sheet">
        <div class="sheet-header">
          <h3 class="sheet-title">My order</h3>
          <button class="sheet-close" @click="showCart = false" aria-label="Close">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12" /></svg>
          </button>
        </div>
        <p class="cart-hint">Show this to your waiter — nothing is ordered or paid through this app.</p>
        <div class="cart-list">
          <div v-for="dish in m.cartItems.value" :key="dish.original_name + dish.source_lang" class="cart-item">
            <div class="cart-item-names">
              <p class="cart-item-translated">{{ dish.translated_name }}</p>
              <p class="cart-item-original">{{ dish.original_name }}</p>
            </div>
            <button class="cart-item-remove" @click="m.toggleCart(dish)" aria-label="Remove">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12" /></svg>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.view {
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
  position: relative;
}

.view-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 16px 4px;
}

.view-title {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 600;
  margin: 0;
}

.back-btn {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 4px;
  display: grid;
  place-items: center;
}

.header-spacer {
  width: 32px;
}

.top-bar {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 8px 20px 4px;
}

.search {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  height: 44px;
  padding: 0 12px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  color: var(--text-muted);
}

.search input {
  flex: 1;
  min-width: 0;
  border: none;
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
  border-radius: 12px;
  border: none;
  background: var(--accent);
  color: var(--accent-text);
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.scroll {
  flex: 1;
  overflow-y: auto;
  position: relative;
}

.origin-section {
  padding: 8px 20px 4px;
}

.origin-heading {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 10px;
}

.origin-heading h3 {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 700;
  margin: 0;
}

.change-btn {
  background: none;
  border: none;
  color: var(--accent);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  padding: 4px 0;
}

.origin-card {
  background: var(--accent);
  border-radius: 20px;
  padding: 18px;
  display: flex;
  align-items: center;
  gap: 16px;
  color: var(--accent-text);
}

.origin-body {
  flex: 1;
  min-width: 0;
}

.origin-country {
  font-family: var(--font-display);
  font-size: 30px;
  font-weight: 700;
  line-height: 1.05;
}

.origin-sub {
  font-size: 13px;
  opacity: 0.75;
  margin-top: 4px;
}

.origin-langs {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 10px;
}

.lang-pill {
  font-size: 11.5px;
  font-weight: 700;
  padding: 5px 10px;
  border-radius: 999px;
}

.lang-pill.source {
  background: var(--surface);
  color: var(--accent-text);
}

.lang-pill.target {
  background: rgba(0, 0, 0, 0.18);
  color: var(--accent-text);
}

.origin-flag {
  font-size: 52px;
  flex-shrink: 0;
  width: 84px;
  height: 84px;
  border-radius: 999px;
  background: var(--surface);
  display: grid;
  place-items: center;
}

.total-label {
  font-size: 12.5px;
  color: var(--text-muted);
  margin: 10px 0 0;
}

.pill-nav {
  position: sticky;
  top: 0;
  z-index: 5;
  background: var(--bg);
  border-bottom: 1px solid var(--border);
  margin-top: 10px;
}

.pill-row {
  display: flex;
  gap: 8px;
  padding: 8px 20px;
  overflow-x: auto;
  scrollbar-width: none;
}
.pill-row::-webkit-scrollbar {
  display: none;
}

.course-pill {
  flex-shrink: 0;
  height: 38px;
  padding: 0 14px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--pill);
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: 7px;
  cursor: pointer;
}

.course-pill .pill-count {
  font-size: 11px;
  color: var(--text-muted);
}

.course-pill.active {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-text);
}

.course-pill.active .pill-count {
  color: var(--accent-text);
  opacity: 0.75;
}

.status-text {
  text-align: center;
  color: var(--text-muted);
  font-size: 14px;
  padding: 24px 0;
}
.status-text.error {
  color: var(--danger);
}

.empty-state {
  text-align: center;
  padding: 48px 32px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.empty-title {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 700;
  margin: 0;
}

.empty-sub {
  font-size: 13.5px;
  color: var(--text-muted);
  margin: 0;
}

.course-section {
  padding: 16px 20px 4px;
}

.section-heading {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 10px;
}

.section-heading h3 {
  font-family: var(--font-display);
  font-size: 18px;
  font-weight: 700;
  margin: 0;
}

.section-count {
  font-size: 12.5px;
  color: var(--text-muted);
}

.dish-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.dish-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.dish-photo-wrap {
  height: 100px;
  position: relative;
  background: var(--pill);
}

.dish-photo {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.dish-photo-fallback {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  padding: 6px;
}

.fallback-text {
  font-size: 18px;
  font-weight: 700;
  text-align: center;
  line-height: 1.15;
  color: var(--text-muted);
}

.fallback-label {
  font-size: 9px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-placeholder);
}

.cart-toggle {
  position: absolute;
  top: 7px;
  right: 7px;
  width: 30px;
  height: 30px;
  border-radius: 999px;
  border: none;
  background: var(--surface);
  color: var(--text-muted);
  display: grid;
  place-items: center;
  cursor: pointer;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.15);
}

.cart-toggle.active {
  color: var(--danger);
}

.dish-body {
  padding: 9px 10px 11px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.dish-top-row {
  min-height: 18px;
}

.dietary-tag {
  font-size: 10.5px;
  font-weight: 600;
  background: var(--accent-glow);
  color: var(--accent);
  padding: 2px 8px;
  border-radius: 999px;
}

.dish-translated {
  font-weight: 700;
  font-size: 14.5px;
  line-height: 1.2;
  margin: 2px 0 0;
}

.dish-original {
  font-size: 11.5px;
  color: var(--text-muted);
  font-style: italic;
  margin: 0;
}

.dish-menu-source {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 10.5px;
  color: var(--text-placeholder);
  margin: 3px 0 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.end-footer {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  text-align: center;
  color: var(--text-placeholder);
  font-size: 12.5px;
  padding: 24px 0 100px;
}

.clear-history-btn {
  background: none;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--danger);
  font-size: 12px;
  font-weight: 600;
  padding: 8px 16px;
  cursor: pointer;
}

.cart-fab {
  position: absolute;
  bottom: 20px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 20px;
  border-radius: 999px;
  border: none;
  background: var(--accent);
  color: var(--accent-text);
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25);
}

.sheet-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: flex-end;
  z-index: 20;
}

.sheet {
  width: 100%;
  max-height: 75vh;
  overflow-y: auto;
  background: var(--bg);
  border-radius: 20px 20px 0 0;
  padding: 18px 20px calc(20px + env(safe-area-inset-bottom, 0px));
}

.sheet-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.sheet-title {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 700;
  margin: 0 0 12px;
}

.sheet-close {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 4px;
}

.lang-options {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.lang-option {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 10px;
  border: none;
  background: none;
  border-radius: 10px;
  color: var(--text);
  font-size: 15px;
  cursor: pointer;
  text-align: left;
}

.lang-option.active {
  background: var(--pill);
  font-weight: 600;
}

.lang-option-flag {
  font-size: 20px;
}

.cart-hint {
  font-size: 12.5px;
  color: var(--text-muted);
  margin: 0 0 14px;
}

.cart-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cart-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border);
}

.cart-item-translated {
  font-weight: 600;
  font-size: 15px;
  margin: 0;
}

.cart-item-original {
  font-size: 12px;
  color: var(--text-muted);
  margin: 2px 0 0;
}

.cart-item-remove {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 6px;
}
.menu-caution {
  margin: 0 0 14px;
}
</style>
