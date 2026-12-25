import { ref, watch } from 'vue'
import { useDeviceId } from './useDeviceId'
import { loadHomeCurrency, saveHomeCurrency } from '../lib/currency'
import { apiError } from '../lib/apiError'

/**
 * Manages the image-translate flow: capturing/selecting a photo, sending
 * it to the backend, and holding whatever structured result comes back
 * (a dish list for a menu, a place match for a restaurant/landmark, or
 * plain extracted+translated text for everything else).
 *
 * The image is converted to base64 client-side and sent directly in the
 * request body -- no separate upload step, no image ever touches any
 * host other than this app's own backend.
 *
 * The cart is DELIBERATELY separate from the per-scan result state: it's
 * not touched by reset(), so ordering across several scans (a whole
 * multi-page menu, say) accumulates into one list rather than getting
 * wiped out every time a new photo is taken. It's quantity-aware rather
 * than a plain boolean toggle -- "collate the order to show the waiter"
 * genuinely means being able to say "2x edamame", not just "some
 * edamame, yes or no".
 */
/**
 * Manages the image-translate flow: capturing/selecting a photo, sending
 * it to the backend, and holding whatever structured result comes back
 * (a dish list for a menu, a place match for a restaurant/landmark, or
 * plain extracted+translated text for everything else).
 *
 * The image is converted to base64 client-side and sent directly in the
 * request body -- no separate upload step, no image ever touches any
 * host other than this app's own backend.
 *
 * The cart is DELIBERATELY separate from the per-scan result state: it's
 * not touched by reset(), so an order the user has already decided on
 * survives a scan being replaced, not just accumulated. It's
 * quantity-aware rather than a plain boolean toggle -- "collate the order
 * to show the waiter" genuinely means being able to say "2x edamame",
 * not just "some edamame, yes or no".
 *
 * dishes/cart are plain in-memory state -- NOT persisted to localStorage.
 * A page reload or the app being closed clears them, by design: the
 * permanent, cross-session dish archive (dishStore.py's cache, browsable
 * via MenuBrowserView.vue / GET /dishes) is where anything worth keeping
 * long-term already lives regardless of this in-memory state, so nothing
 * scanned is actually lost even without persisting the session itself.
 *
 * Default behavior on a new scan is to REPLACE the previously-shown
 * dishes, not accumulate them -- if there's anything already showing when
 * a new scan completes, the user is asked whether to keep accumulating
 * instead; declining (or dismissing) replaces, which is the more
 * intuitive default for "I just scanned a different menu" versus "this
 * is page 2 of the same menu".
 */
export function useImageTranslate() {
  const deviceId = useDeviceId()

  const targetLang = ref('en')
  // What KIND of image this is expected to be (menu, restaurant, sign,
  // etc.) -- feeds the vision classification step's "Expected content
  // type" hint only. Kept SEPARATE from context below -- see the
  // ImageTranslateRequest docstring in main.py for why these were split.
  const imageTypeHint = ref('General')
  // The translation "setting" -- same concept as TextTranslateView's and
  // RealtimeView's context (bound via SettingSelect.vue): General, Office,
  // Sermon, or a custom free-text value the user types. Drives glossary
  // scoping and translation-memory/history scoping, exactly like those
  // other views. Typing a custom value here is how a glossary entry
  // scoped to that context gets applied to image-scanned content.
  const context = ref('General')
  // Where the photo was taken: judged by the vision model from the photo
  // itself (script, currency, addresses), not typed in.
  const country = ref('')
  // Menu prices are converted on the phone (lib/currency.js), so changing
  // this updates every price without a rescan. Defaults to the phone's
  // region; '' turns conversion off.
  const homeCurrency = ref(loadHomeCurrency())
  watch(homeCurrency, saveHomeCurrency)

  const previewUrl = ref('')
  const isLoading = ref(false)
  const errorMessage = ref('')

  const category = ref('')
  const confidence = ref(0)
  const detectedLang = ref('')

  const dishes = ref([]) // see the replace-vs-accumulate note above
  const scannedMenuCount = ref(0)
  const cart = ref([]) // { key, original_name, translated_name, price, currency, quantity }

  const place = ref(null)
  const showNotFoundTooltip = ref(false)
  const extractedText = ref('')
  const translatedText = ref('')

  // Wall-of-text region selection: populated by detectAndScan() before
  // the full analyze flow runs, so the user can pick a specific block of
  // text instead of translating the whole photo. Skipped automatically
  // (falls straight through to the normal full-image flow) whenever
  // Google Vision isn't configured, the call fails, or the photo only
  // has one text block anyway -- there's nothing meaningful to choose
  // between in that case.
  const regions = ref([])
  const awaitingRegionChoice = ref(false)
  const naturalImageSize = ref({ width: 0, height: 0 })
  const pendingFile = ref(null)
  const pendingImageBase64 = ref(null)
  // Multi-select: a Set of indices into `regions` currently chosen.
  // Regions whose bounding box is roughly square get pre-selected
  // automatically when detected -- a squarish block (as opposed to a
  // long, thin line) is more likely to be a distinct, standalone item
  // worth translating (a price tag, a label, a stamp) than a fragment
  // of a longer running paragraph, so this saves having to tap every
  // one of those by hand.
  const selectedRegionIndices = ref(new Set())
  // Populated by translateSelectedRegions() -- one entry per translated
  // region, in the same order they were selected in.
  const regionResults = ref([])

  function reset() {
    previewUrl.value = ''
    errorMessage.value = ''
    category.value = ''
    confidence.value = 0
    detectedLang.value = ''
    // country is kept like dishes: it labels the menu still showing.
    // dishes and scannedMenuCount are NOT cleared here -- reset() runs at
    // the start of every scan, before the replace-vs-accumulate decision
    // in the scan-success handler below gets to run. Clearing them here
    // unconditionally would make that decision moot.
    place.value = null
    showNotFoundTooltip.value = false
    extractedText.value = ''
    translatedText.value = ''
    regions.value = []
    awaitingRegionChoice.value = false
    naturalImageSize.value = { width: 0, height: 0 }
    selectedRegionIndices.value = new Set()
    regionResults.value = []
  }

  /**
   * Roughly square bounding box (neither side more than ~40% longer than
   * the other) -- a heuristic for "this is probably a standalone block"
   * rather than one fragment of a longer paragraph, which tends to be
   * long and thin. Used only to decide what gets pre-selected by
   * default; the user can still deselect or add any region regardless.
   */
  function isSquareish(vertices) {
    if (!vertices || vertices.length < 2) return false
    const xs = vertices.map((v) => v.x)
    const ys = vertices.map((v) => v.y)
    const width = Math.max(...xs) - Math.min(...xs)
    const height = Math.max(...ys) - Math.min(...ys)
    if (width <= 0 || height <= 0) return false
    const ratio = width > height ? height / width : width / height
    return ratio >= 0.7
  }

  function clearScannedDishes() {
    dishes.value = []
    scannedMenuCount.value = 0
  }

  /**
   * Manual "start fresh" action -- e.g. after leaving one restaurant and
   * heading to the next. Clears both dishes and the cart; the automatic
   * replace-vs-accumulate prompt in the scan-success handler only ever
   * touches dishes, not the cart, so this is the only way to clear an
   * in-progress order deliberately.
   */
  function startNewSession() {
    dishes.value = []
    cart.value = []
    scannedMenuCount.value = 0
  }

  // `option` is one entry of dish.price_options: each size is its own line
  // in the order. An order line passed back in keeps the key it was given.
  function dishKey(dish, option = null) {
    if (dish.key) return dish.key
    if (option) return `${dish.original_name}|${option.price}|${option.label}`
    // original_name + price rather than just the name: the same dish
    // name could legitimately appear at two different prices across two
    // different scanned menus (a lunch set vs. an à la carte item, say).
    return `${dish.original_name}|${dish.price}`
  }

  function cartQuantityFor(dish, option = null) {
    const key = dishKey(dish, option)
    const item = cart.value.find((i) => i.key === key)
    return item ? item.quantity : 0
  }

  function addToCart(dish, option = null) {
    const key = dishKey(dish, option)
    const existing = cart.value.find((i) => i.key === key)
    if (existing) {
      existing.quantity++
    } else {
      cart.value.push({
        key,
        original_name: dish.original_name,
        translated_name: dish.translated_name,
        // null: the dish has no sizes. '' : it has, but the menu doesn't
        // name this one.
        size_label: option ? option.label : null,
        translated_size_label: option ? option.translated_label : null,
        price: option ? option.price : dish.price,
        currency: dish.currency,
        amount: (option ? option.amount : dish.amount) ?? null,
        currency_code: dish.currency_code ?? null,
        quantity: 1,
      })
    }
  }

  function removeFromCart(dish, option = null) {
    const key = dishKey(dish, option)
    const idx = cart.value.findIndex((i) => i.key === key)
    if (idx === -1) return
    if (cart.value[idx].quantity > 1) {
      cart.value[idx].quantity--
    } else {
      cart.value.splice(idx, 1)
    }
  }

  function clearCart() {
    cart.value = []
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => {
        // reader.result is "data:image/jpeg;base64,AAAA..." -- strip the
        // prefix, since the backend expects raw base64 only.
        const base64 = reader.result.split(',')[1]
        resolve(base64)
      }
      reader.onerror = reject
      reader.readAsDataURL(file)
    })
  }

  /**
   * Tries to get the user's GPS position for the places lookup. Resolves
   * to null (not rejects) on denial or any failure -- location sharing is
   * optional, and a missing position just means the places search falls
   * back to the country field alone.
   */
  function getLocation() {
    return new Promise((resolve) => {
      if (!navigator.geolocation) {
        resolve(null)
        return
      }
      navigator.geolocation.getCurrentPosition(
        (pos) => resolve({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }),
        () => resolve(null),
        { timeout: 5000 },
      )
    })
  }

  /**
   * Entry point views should call instead of translateImage() directly.
   * Menu scans go straight to the full analysis. Everything else tries
   * region detection first; only shows the picker when it actually
   * found more than one distinct block of text worth choosing between.
   */
  async function detectAndScan(original) {
    reset()
    isLoading.value = true
    const file = await normalizeImage(original)
    previewUrl.value = URL.createObjectURL(file)

    const imageBase64 = await fileToBase64(file)
    pendingFile.value = file
    pendingImageBase64.value = imageBase64

    // A menu needs the whole photo: picking blocks separates dishes from
    // their prices and set contents.
    if (imageTypeHint.value === 'menu') {
      await translateImage(file, imageBase64)
      return
    }

    try {
      const res = await fetch('/detect-regions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_base64: imageBase64 }),
      })
      const data = res.ok ? await res.json() : { available: false, regions: [] }

      if (data.available && data.regions?.length > 1) {
        regions.value = data.regions
        selectedRegionIndices.value = new Set(
          data.regions
            .map((r, i) => (isSquareish(r.vertices) ? i : null))
            .filter((i) => i !== null)
        )
        isLoading.value = false
        awaitingRegionChoice.value = true
        return // wait for the user to adjust the selection or choose "whole photo"
      }
    } catch {
      // Detection failing is never fatal -- fall straight through to the
      // normal whole-image flow below, exactly as if it wasn't configured.
    }

    await translateImage(file, imageBase64)
  }

  /**
   * Re-encodes the photo upright (EXIF rotation applied) and at most
   * MAX_SIDE px on its long side. Text-detection boxes then use the same
   * pixel grid the browser shows, so overlays land on the right spot even
   * for a sideways phone photo -- and the upload is a fraction the size.
   * Falls back to the original file if the browser can't decode it.
   */
  const MAX_SIDE = 2200
  async function normalizeImage(file) {
    try {
      const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
      const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height))
      const canvas = document.createElement('canvas')
      canvas.width = Math.round(bitmap.width * scale)
      canvas.height = Math.round(bitmap.height * scale)
      canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height)
      bitmap.close?.()
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9))
      return blob || file
    } catch {
      return file
    }
  }

  function selectAllRegions() {
    selectedRegionIndices.value = new Set(regions.value.map((_, i) => i))
  }

  /**
   * Toggles one region's selected state. Overlay stays visible so the
   * user can keep adjusting the selection before translating.
   */
  function toggleRegionSelection(index) {
    const next = new Set(selectedRegionIndices.value)
    if (next.has(index)) next.delete(index)
    else next.add(index)
    selectedRegionIndices.value = next
  }

  /**
   * Translates every currently-selected region together in one request
   * (not one call per region) -- see /translate/regions in main.py.
   * Populates regionResults rather than translatedText/extractedText,
   * since there can be several results at once here, not just one.
   */
  async function translateSelectedRegions() {
    if (selectedRegionIndices.value.size === 0) return

    awaitingRegionChoice.value = false
    isLoading.value = true
    errorMessage.value = ''

    const selectedIndices = [...selectedRegionIndices.value]
      .sort((a, b) => a - b)
      .filter((i) => regions.value[i].text.trim())
    const selectedTexts = selectedIndices.map((i) => regions.value[i].text)

    try {
      const res = await fetch('/translate/regions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          texts: selectedTexts,
          target_lang: targetLang.value,
          context: context.value,
          // The ONLY category-like signal available here at all --
          // /detect-regions deliberately never runs Cohere classification
          // (that's what keeps it fast and free), so there's no real
          // "was this a menu" answer to check the way the full scan flow
          // has. The pre-scan hint is the best available proxy.
          is_menu: imageTypeHint.value === 'menu',
          device_id: deviceId,
        }),
      })
      if (!res.ok) {
        throw await apiError(res, 'Something went wrong with that image. Please try again.')
      }
      const data = await res.json()
      category.value = 'general'
      confidence.value = 1
      // Same order as sent: remember which box on the photo each came from.
      regionResults.value = (data.results ?? []).map((r, k) => ({ ...r, regionIndex: selectedIndices[k] }))
    } catch (err) {
      errorMessage.value = err.message || 'Something went wrong translating those regions.'
    } finally {
      isLoading.value = false
    }
  }

  /**
   * Goes back to the region picker after translating -- keeps the
   * current selection intact (so adjusting means adding/removing a few
   * boxes, not starting over) but clears regionResults, since those
   * would no longer match once the selection changes.
   */
  function reselectRegions() {
    regionResults.value = []
    awaitingRegionChoice.value = true
  }

  /** "Translate whole photo instead" -- falls back to the full analyze flow. */
  async function useWholeImageInstead() {
    awaitingRegionChoice.value = false
    await translateImage(pendingFile.value, pendingImageBase64.value)
  }

  // reset() and previewUrl are deliberately owned by detectAndScan() alone
  // (the one real entry point) -- translateImage() just does the actual
  // analysis call, whether reached directly from detectAndScan (no
  // regions worth choosing between) or via useWholeImageInstead (the user
  // explicitly chose to skip the region picker). Neither caller path
  // should re-clear previewUrl right after setting it up.
  async function translateImage(file, precomputedBase64 = null) {
    isLoading.value = true

    try {
      const imageBase64 = precomputedBase64 || await fileToBase64(file)
      const location = await getLocation()

      const res = await fetch('/translate/image', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_base64: imageBase64,
          image_context: imageTypeHint.value,
          image_location: 'Unknown',
          image_purpose: 'General',
          target_lang: targetLang.value,
          context: context.value,
          country: '',
          latitude: location?.latitude ?? null,
          longitude: location?.longitude ?? null,
          home_currency: null, // converted on the phone instead
          device_id: deviceId,
        }),
      })

      if (!res.ok) {
        throw await apiError(res, 'Something went wrong with that image. Please try again.')
      }

      const data = await res.json()
      category.value = data.category
      confidence.value = data.confidence
      detectedLang.value = data.detected_lang ?? ''
      country.value = data.country ?? ''
      if (data.category === 'menu' && data.dishes?.length) {
        // Default is REPLACE, not accumulate -- scanning a new photo
        // usually means a different menu, not another page of the same
        // one. Only asks when there's actually something to choose
        // between (dishes already showing from a previous scan);
        // declining/dismissing the prompt replaces, matching the default.
        const shouldAccumulate = dishes.value.length > 0 && confirm(
          `You have ${dishes.value.length} dish${dishes.value.length === 1 ? '' : 'es'} from a previous scan showing. ` +
          `Keep them together with this new scan? Choose Cancel to replace them with just this scan.`
        )
        if (shouldAccumulate) {
          dishes.value = [...dishes.value, ...data.dishes]
          scannedMenuCount.value += 1
        } else {
          dishes.value = data.dishes
          scannedMenuCount.value = 1
        }
      }
      place.value = data.place ?? null
      showNotFoundTooltip.value = data.show_not_found_tooltip ?? false
      extractedText.value = data.extracted_text ?? ''
      translatedText.value = data.translated_text ?? ''
    } catch (err) {
      errorMessage.value = err.message || 'Something went wrong translating that image.'
    } finally {
      isLoading.value = false
    }
  }

  return {
    targetLang,
    imageTypeHint,
    context,
    country,
    homeCurrency,
    previewUrl,
    isLoading,
    errorMessage,
    category,
    confidence,
    detectedLang,
    dishes,
    scannedMenuCount,
    place,
    showNotFoundTooltip,
    extractedText,
    translatedText,
    cart,
    cartQuantityFor,
    addToCart,
    removeFromCart,
    clearCart,
    clearScannedDishes,
    startNewSession,
    regions,
    awaitingRegionChoice,
    naturalImageSize,
    selectedRegionIndices,
    regionResults,
    detectAndScan,
    toggleRegionSelection,
    selectAllRegions,
    translateSelectedRegions,
    reselectRegions,
    useWholeImageInstead,
    translateImage,
    reset,
  }
}

