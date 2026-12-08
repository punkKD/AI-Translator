import { ref, computed, watch } from 'vue'

/**
 * Drives the menu-browser page: fetches every dish scanned so far for a
 * given source/target language pair, groups them by course, and manages
 * search (with a 3-way scope: both / source-only / target-only, matching
 * the prototype this was built from), scroll-spy for the course pills,
 * and a cart of dishes the user wants to show a waiter.
 *
 * The scroll-spy logic mirrors the working prototype closely: a "locked"
 * flag suppresses the scroll listener briefly after a pill-click-triggered
 * programmatic scroll, so the two don't fight each other and cause the
 * active pill to flicker.
 */
export function useMenuBrowser() {
  const sourceLang = ref('ko')
  const targetLang = ref('en')

  const dishes = ref([])
  const availableSourceLangs = ref([])
  const isLoading = ref(false)
  const errorMessage = ref('')

  const query = ref('')
  const scope = ref('all') // 'all' | 'source' | 'target'

  const activeCourse = ref('')
  const sectionEls = ref({}) // course -> DOM element, set by the view via refs
  const pillEls = ref({}) // course -> DOM element
  let scrollerEl = null
  let pillRowEl = null
  let locked = false
  let unlockTimer = null

  const cart = ref(new Set())

  async function fetchDishes() {
    isLoading.value = true
    errorMessage.value = ''
    try {
      const params = new URLSearchParams({ target_lang: targetLang.value })
      if (sourceLang.value) params.set('source_lang', sourceLang.value)

      const res = await fetch(`/dishes?${params}`)
      if (!res.ok) throw new Error(`Request failed (${res.status})`)

      const data = await res.json()
      dishes.value = data.dishes ?? []
      availableSourceLangs.value = data.available_source_langs ?? []
    } catch (err) {
      errorMessage.value = err.message || 'Could not load scanned dishes.'
    } finally {
      isLoading.value = false
    }
  }

  /**
   * Wipes the permanent, cross-session dish archive entirely -- distinct
   * from ImageTranslateView's in-session "Start new session", which only
   * clears what one device is currently showing without touching this
   * shared backend archive at all. Re-fetches afterward so the (now
   * empty) list reflects reality immediately rather than showing stale
   * dishes until the next reload.
   */
  async function clearHistory() {
    isLoading.value = true
    errorMessage.value = ''
    try {
      const res = await fetch('/dishes', { method: 'DELETE' })
      if (!res.ok) throw new Error(`Request failed (${res.status})`)
      await fetchDishes()
    } catch (err) {
      errorMessage.value = err.message || 'Could not clear the dish history.'
      isLoading.value = false
    }
  }

  function dishKey(dish) {
    return `${dish.original_name}|${dish.source_lang}`
  }

  function matchesQuery(dish) {
    const q = query.value.trim().toLowerCase()
    if (!q) return true
    const source = dish.original_name.toLowerCase()
    const target = `${dish.translated_name} ${dish.dietary_tags.join(' ')}`.toLowerCase()
    if (scope.value === 'source') return source.includes(q)
    if (scope.value === 'target') return target.includes(q)
    return source.includes(q) || target.includes(q)
  }

  const COURSE_ORDER = ['Appetizer', 'Soup', 'Salad', 'Main Course', 'Alcoholic Drinks', 'Drinks', 'Dessert', 'Others']

  const sections = computed(() => {
    const filtered = dishes.value.filter(matchesQuery)
    return COURSE_ORDER
      .map((course) => ({
        course,
        dishes: filtered.filter((d) => d.course === course),
      }))
      .filter((sec) => sec.dishes.length > 0)
  })

  const noResults = computed(() => sections.value.length === 0 && dishes.value.length > 0)

  function cycleScope() {
    const order = ['all', 'source', 'target']
    scope.value = order[(order.indexOf(scope.value) + 1) % 3]
  }

  function setScroller(el) {
    scrollerEl = el
  }

  function setPillRow(el) {
    pillRowEl = el
  }

  function setSectionEl(course, el) {
    if (el) sectionEls.value[course] = el
  }

  function setPillEl(course, el) {
    if (el) pillEls.value[course] = el
  }

  function spy() {
    if (!scrollerEl) return
    if (locked) {
      clearTimeout(unlockTimer)
      unlockTimer = setTimeout(() => { locked = false; spy() }, 140)
      return
    }
    const ids = sections.value.map((s) => s.course)
    const line = scrollerEl.scrollTop + 60 + 12
    let current = ids[0] || ''
    for (const id of ids) {
      const el = sectionEls.value[id]
      if (el && el.offsetTop <= line) current = id
    }
    const lastId = ids[ids.length - 1]
    const lastEl = lastId ? sectionEls.value[lastId] : null
    if (lastEl && scrollerEl.scrollTop + scrollerEl.clientHeight >= lastEl.offsetTop + lastEl.offsetHeight + 400 - 4) {
      current = lastId
    }
    if (current && current !== activeCourse.value) activeCourse.value = current
  }

  function goToCourse(course) {
    activeCourse.value = course
    const el = sectionEls.value[course]
    if (!scrollerEl || !el) return
    locked = true
    clearTimeout(unlockTimer)
    unlockTimer = setTimeout(() => { locked = false }, 900)
    scrollerEl.scrollTo({ top: Math.max(0, el.offsetTop - 60), behavior: 'smooth' })
  }

  // Keep the active pill scrolled into view within the pill row itself,
  // same as the prototype -- otherwise the active pill can end up
  // scrolled off-screen in a long course list.
  watch(activeCourse, (course) => {
    const pill = pillEls.value[course]
    if (!pill || !pillRowEl) return
    pillRowEl.scrollTo({
      left: Math.max(0, pill.offsetLeft - (pillRowEl.clientWidth - pill.offsetWidth) / 2),
      behavior: 'smooth',
    })
  })

  watch(sections, (secs) => {
    if (!secs.some((s) => s.course === activeCourse.value)) {
      activeCourse.value = secs[0]?.course || ''
    }
  })

  function toggleCart(dish) {
    const key = dishKey(dish)
    const next = new Set(cart.value)
    if (next.has(key)) next.delete(key)
    else next.add(key)
    cart.value = next
  }

  function isInCart(dish) {
    return cart.value.has(dishKey(dish))
  }

  const cartItems = computed(() => dishes.value.filter((d) => cart.value.has(dishKey(d))))

  return {
    sourceLang, targetLang,
    dishes, availableSourceLangs, isLoading, errorMessage,
    query, scope, cycleScope,
    sections, noResults, activeCourse,
    setScroller, setPillRow, setSectionEl, setPillEl, spy, goToCourse,
    cart, cartItems, toggleCart, isInCart,
    fetchDishes,
    clearHistory,
  }
}
