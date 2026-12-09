<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useGlossaryAdmin, glossaryDraft } from '../composables/useGlossaryAdmin'
import { useAccount } from '../composables/useAccount'
import { useBackLayer } from '../composables/useBackNavigation'
import { TARGET_LANGUAGES, labelFor } from '../constants/languages'

const emit = defineEmits(['back', 'navigate'])
const g = useGlossaryAdmin()
const account = useAccount()

// Open for editor and admin accounts. Before the first account exists,
// the ADMIN_PIN opens it instead.
const viaAccount = computed(() => account.canEditGlossary.value)
const unlocked = computed(() => viaAccount.value || Boolean(g.pin.value))

// ---------------------------------------------------------------- unlock --
const pinInput = ref('')
const remember = ref(false)
const unlockError = ref('')
const unlocking = ref(false)

async function unlock() {
  unlockError.value = ''
  unlocking.value = true
  try {
    await g.unlock(pinInput.value.trim(), remember.value)
    pinInput.value = ''
    await g.load()
    openDraftIfAny()
  } catch (err) {
    unlockError.value = err.message
  } finally {
    unlocking.value = false
  }
}

// ------------------------------------------------------------------ list --
const tab = ref('private') // 'private' | 'public'
const query = ref('')

const visible = computed(() => {
  const q = query.value.trim().toLowerCase()
  return g.entries.value
    .filter((e) => e.scope === tab.value)
    .filter((e) => !q || e.term.toLowerCase().includes(q) || summary(e).toLowerCase().includes(q))
})

const counts = computed(() => ({
  private: g.entries.value.filter((e) => e.scope === 'private').length,
  public: g.entries.value.filter((e) => e.scope === 'public').length,
}))

function translationsOf(entry) {
  const forced = entry.forced_translation
  return typeof forced === 'string' ? { en: forced } : { ...forced }
}

function summary(entry) {
  const t = translationsOf(entry)
  const parts = [t.en || t.default]
  if (t.zh) parts.push(t.zh)
  return parts.filter(Boolean).join(' · ')
}

// ------------------------------------------------------------------ form --
const form = ref(null) // { id, term, en, zh, scope, context, source_lang }
const formError = ref('')
const saving = ref(false)
const confirmDelete = ref(false)

useBackLayer(() => form.value, () => (form.value = null))

function openNew(prefill = {}) {
  formError.value = ''
  confirmDelete.value = false
  form.value = {
    id: null,
    term: prefill.term || '',
    en: prefill.en || '',
    zh: prefill.zh || '',
    scope: prefill.scope || tab.value,
    context: prefill.context || 'wmd',
    source_lang: prefill.source_lang || 'ko',
  }
}

function openEdit(entry) {
  const t = translationsOf(entry)
  formError.value = ''
  confirmDelete.value = false
  form.value = {
    id: entry.id,
    term: entry.term,
    en: t.en || t.default || '',
    zh: t.zh || '',
    scope: entry.scope,
    context: entry.context || 'wmd',
    source_lang: entry.source_lang || 'ko',
  }
}

async function save() {
  const f = form.value
  formError.value = ''
  if (!f.term.trim() || !f.en.trim()) {
    formError.value = 'The word and its English translation are both needed.'
    return
  }
  if (f.scope === 'private' && !f.context.trim()) {
    formError.value = 'A private entry needs the setting it applies to (e.g. wmd).'
    return
  }
  saving.value = true
  try {
    const translations = { en: f.en.trim() }
    if (f.zh.trim()) translations.zh = f.zh.trim()
    const saved = await g.save(
      {
        term: f.term.trim(),
        translations,
        source_lang: f.source_lang,
        scope: f.scope,
        // Public entries apply under every setting.
        context: f.scope === 'private' ? f.context.trim() : null,
      },
      f.id,
    )
    tab.value = saved.scope
    form.value = null
  } catch (err) {
    formError.value = err.message
  } finally {
    saving.value = false
  }
}

async function remove() {
  if (!confirmDelete.value) {
    confirmDelete.value = true
    return
  }
  try {
    await g.remove(form.value.id)
    form.value = null
  } catch (err) {
    formError.value = err.message
  }
}

function openDraftIfAny() {
  if (!glossaryDraft.value) return
  const draft = glossaryDraft.value
  glossaryDraft.value = null
  const existing = draft.id && g.entries.value.find((e) => e.id === draft.id)
  if (existing) openEdit(existing)
  else openNew(draft)
}

async function open() {
  await g.load()
  openDraftIfAny()
}

onMounted(() => {
  if (unlocked.value) open()
})
// The account loads after the screen on a fresh start.
watch(viaAccount, (yes) => {
  if (yes && !g.entries.value.length) open()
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
      <h2 class="view-title">Glossary</h2>
      <button v-if="g.pin.value && !viaAccount" class="lock-btn" @click="g.lock()">Lock</button>
    </header>

    <!-- Accounts exist: editors and admins only -->
    <div v-if="!unlocked && !account.setupNeeded.value" class="unlock">
      <p v-if="account.user.value" class="hint">
        Your account can't edit the glossary. Ask an admin to make you an editor.
      </p>
      <template v-else>
        <p class="hint">Log in with an editor or admin account to open the glossary.</p>
        <button class="primary" @click="emit('navigate', 'account')">Log in</button>
      </template>
    </div>

    <!-- PIN gate, before the first account exists -->
    <form v-else-if="!unlocked" class="unlock" @submit.prevent="unlock">
      <p class="hint">Enter the glossary PIN (ADMIN_PIN in the server's .env).</p>
      <input
        v-model="pinInput"
        class="pin"
        type="password"
        inputmode="numeric"
        autocomplete="current-password"
        placeholder="PIN"
        autofocus
      />
      <label class="remember">
        <input v-model="remember" type="checkbox" />
        Remember on this phone
      </label>
      <p v-if="unlockError" class="error" role="alert">{{ unlockError }}</p>
      <button class="primary" :disabled="!pinInput.trim() || unlocking">
        {{ unlocking ? 'Checking…' : 'Unlock' }}
      </button>
    </form>

    <template v-else>
      <div class="tabs" role="tablist">
        <button class="tab" :class="{ on: tab === 'private' }" role="tab" @click="tab = 'private'">
          Private <span class="count">{{ counts.private }}</span>
        </button>
        <button class="tab" :class="{ on: tab === 'public' }" role="tab" @click="tab = 'public'">
          Public <span class="count">{{ counts.public }}</span>
        </button>
      </div>
      <p class="hint">
        {{ tab === 'private'
          ? 'Only used when the setting matches (e.g. wmd). Only editors and admins can see it.'
          : 'Used in every translation. Only add words that always translate the same way.' }}
      </p>

      <input v-model="query" class="search" type="search" placeholder="Search words or translations" />

      <p v-if="g.isLoading.value" class="hint">Loading…</p>
      <p v-else-if="g.errorMessage.value" class="error">{{ g.errorMessage.value }}</p>
      <p v-else-if="!visible.length" class="hint">{{ query ? 'No matches.' : 'No entries yet.' }}</p>

      <ul class="list">
        <li v-for="e in visible" :key="e.id">
          <button class="row" @click="openEdit(e)">
            <span class="term">{{ e.term }}</span>
            <span class="arrow">→</span>
            <span class="trans">{{ summary(e) }}</span>
            <span v-if="e.context" class="ctx">{{ e.context }}</span>
          </button>
        </li>
      </ul>

      <button class="fab" @click="openNew()" aria-label="Add a word">+ Add word</button>
    </template>

    <!-- Add / edit sheet -->
    <div v-if="form" class="sheet-backdrop" @click.self="form = null">
      <form class="sheet" @submit.prevent="save">
        <h3 class="sheet-title">{{ form.id ? 'Edit word' : 'Add word' }}</h3>

        <div class="scope">
          <button type="button" class="seg" :class="{ on: form.scope === 'private' }" @click="form.scope = 'private'">Private</button>
          <button type="button" class="seg" :class="{ on: form.scope === 'public' }" @click="form.scope = 'public'">Public</button>
        </div>

        <label class="field">
          <span>Word ({{ labelFor(form.source_lang) }})</span>
          <input v-model="form.term" placeholder="e.g. 야수" />
        </label>
        <label class="field">
          <span>English</span>
          <input v-model="form.en" placeholder="e.g. wild beast" />
        </label>
        <label class="field">
          <span>Chinese <em>(optional)</em></span>
          <input v-model="form.zh" placeholder="e.g. 野兽" />
        </label>
        <p class="hint small">Other languages: the AI picks the wording, guided by the English.</p>

        <div class="field-row">
          <label class="field">
            <span>Word is in</span>
            <select v-model="form.source_lang">
              <option v-for="l in TARGET_LANGUAGES" :key="l.code" :value="l.code">{{ l.label }}</option>
            </select>
          </label>
          <label v-if="form.scope === 'private'" class="field">
            <span>Setting</span>
            <input v-model="form.context" placeholder="wmd" autocapitalize="off" />
          </label>
        </div>

        <p v-if="formError" class="error" role="alert">{{ formError }}</p>

        <div class="sheet-actions">
          <button v-if="form.id" type="button" class="danger" @click="remove">
            {{ confirmDelete ? 'Tap again to delete' : 'Delete' }}
          </button>
          <button type="button" class="ghost" @click="form = null">Cancel</button>
          <button class="primary" :disabled="saving">{{ saving ? 'Saving…' : 'Save' }}</button>
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped>
.view {
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
  padding-bottom: 96px;
}

.view-header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 0 14px;
}

.back-btn {
  background: none;
  border: none;
  color: var(--text);
  cursor: pointer;
  padding: 0;
  display: grid;
  place-items: center;
}

.view-title {
  flex: 1;
  font-family: var(--font-display);
  font-size: 21px;
  font-weight: 600;
  margin: 0;
}

.lock-btn {
  background: var(--pill);
  border: 1px solid var(--border);
  color: var(--text-muted);
  border-radius: 999px;
  padding: 6px 14px;
  font-size: 13px;
  cursor: pointer;
}

.unlock {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 24px;
}

.pin {
  font-size: 24px;
  letter-spacing: 0.3em;
  text-align: center;
}

.remember {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-muted);
  font-size: 14px;
}

.hint {
  color: var(--text-muted);
  font-size: 13.5px;
  line-height: 1.5;
  margin: 0 0 12px;
}

.hint.small {
  font-size: 12.5px;
  margin: -4px 0 4px;
}

.error {
  color: var(--danger);
  font-size: 14px;
  margin: 0;
}

input,
select {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  color: var(--text);
  padding: 12px 14px;
  font-size: 16px; /* 16px stops iOS zooming into the field */
  width: 100%;
  box-sizing: border-box;
}

.remember input {
  width: auto;
}

.tabs {
  display: flex;
  gap: 4px;
  padding: 4px;
  background: var(--pill);
  border-radius: 999px;
  margin-bottom: 10px;
}

.tab {
  flex: 1;
  background: none;
  border: none;
  color: var(--text-muted);
  padding: 8px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
}

.tab.on {
  background: var(--pill-active);
  color: var(--text);
}

.count {
  opacity: 0.6;
  margin-left: 4px;
}

.search {
  margin-bottom: 12px;
}

.list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.row {
  width: 100%;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 8px;
  text-align: left;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 12px 14px;
  color: var(--text);
  font-size: 15.5px;
  cursor: pointer;
}

.term {
  font-weight: 600;
}

.arrow {
  color: var(--text-muted);
}

.trans {
  flex: 1;
  min-width: 0;
}

.ctx {
  font-size: 11px;
  color: var(--accent);
  border: 1px solid var(--accent);
  border-radius: 999px;
  padding: 1px 8px;
}

.fab {
  position: fixed;
  left: 50%;
  transform: translateX(-50%);
  bottom: 24px;
  width: min(440px, calc(100% - 40px));
  background: var(--accent);
  color: var(--accent-text);
  border: none;
  border-radius: 14px;
  padding: 15px;
  font-size: 16px;
  font-weight: 600;
  font-family: var(--font-display);
  cursor: pointer;
}

.primary {
  background: var(--accent);
  color: var(--accent-text);
  border: none;
  border-radius: 12px;
  padding: 13px 18px;
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
}

.primary:disabled {
  opacity: 0.55;
}

.ghost,
.danger {
  background: none;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 13px 14px;
  color: var(--text-muted);
  font-size: 15px;
  cursor: pointer;
}

.danger {
  color: var(--danger);
  margin-right: auto;
}

.sheet-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: flex-end;
  justify-content: center;
  z-index: 20;
}

.sheet {
  width: 100%;
  max-width: 480px;
  max-height: 92dvh;
  overflow-y: auto;
  background: var(--bg);
  border-radius: 20px 20px 0 0;
  padding: 20px 20px 28px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  box-sizing: border-box;
}

.sheet-title {
  margin: 0;
  font-family: var(--font-display);
  font-size: 19px;
}

.scope {
  display: flex;
  gap: 4px;
  padding: 4px;
  background: var(--pill);
  border-radius: 999px;
}

.seg {
  flex: 1;
  background: none;
  border: none;
  color: var(--text-muted);
  padding: 8px;
  border-radius: 999px;
  font-size: 14px;
  cursor: pointer;
}

.seg.on {
  background: var(--pill-active);
  color: var(--text);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1;
}

.field span {
  font-size: 12.5px;
  color: var(--text-muted);
}

.field em {
  font-style: normal;
  opacity: 0.7;
}

.field-row {
  display: flex;
  gap: 10px;
}

.sheet-actions {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
  margin-top: 6px;
}
</style>
