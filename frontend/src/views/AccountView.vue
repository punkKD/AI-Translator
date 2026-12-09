<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useAccount } from '../composables/useAccount'

const props = defineProps({
  // From an invite link (?invite=CODE): opens the sign-up form filled in.
  inviteCode: { type: String, default: '' },
})
const emit = defineEmits(['back'])
const account = useAccount()

const ROLE_LABELS = { user: 'User', editor: 'Editor', admin: 'Admin' }
const ROLE_HINTS = {
  user: 'Translates and keeps their own history.',
  editor: 'Can also edit the shared glossary.',
  admin: 'Can also invite people and change roles.',
}

// ------------------------------------------------------------ logged out --
const mode = ref(props.inviteCode ? 'join' : 'login') // 'login' | 'join'
const username = ref('')
const password = ref('')
const code = ref(props.inviteCode)
const pin = ref('')
const busy = ref(false)
const error = ref('')
const moved = ref(0)

watch(
  () => props.inviteCode,
  (c) => {
    if (c) {
      code.value = c
      mode.value = 'join'
    }
  },
)

async function submit() {
  error.value = ''
  busy.value = true
  try {
    const name = username.value.trim()
    let result
    if (account.setupNeeded.value) result = await account.setUp(pin.value.trim(), name, password.value)
    else if (mode.value === 'join') result = await account.signUp(code.value.trim(), name, password.value)
    else result = await account.logIn(name, password.value)
    moved.value = result.moved || 0
    password.value = ''
    pin.value = ''
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

const canSubmit = computed(() => {
  if (!username.value.trim() || !password.value) return false
  if (account.setupNeeded.value) return Boolean(pin.value.trim())
  if (mode.value === 'join') return Boolean(code.value.trim())
  return true
})

// ------------------------------------------------------------- logged in --
const pwOpen = ref(false)
const pwCurrent = ref('')
const pwNew = ref('')
const pwMessage = ref('')
const pwError = ref('')

async function changePassword() {
  pwError.value = ''
  pwMessage.value = ''
  try {
    await account.changePassword(pwCurrent.value, pwNew.value)
    pwCurrent.value = ''
    pwNew.value = ''
    pwOpen.value = false
    pwMessage.value = 'Password changed. Other phones were logged out.'
  } catch (err) {
    pwError.value = err.message
  }
}

const deleteOpen = ref(false)
const deletePassword = ref('')
const deleteError = ref('')

async function deleteAccount() {
  deleteError.value = ''
  if (!confirm('Delete your account and everything in it? This cannot be undone.')) return
  try {
    await account.deleteAccount(deletePassword.value)
    deletePassword.value = ''
    deleteOpen.value = false
  } catch (err) {
    deleteError.value = err.message
  }
}

// ----------------------------------------------------------------- admin --
const people = ref([])
const invites = ref([])
const adminError = ref('')
const newRole = ref('user')
const newLabel = ref('')
const madeInvite = ref(null) // { code, role, label, link }
const copied = ref(false)

async function loadAdmin() {
  if (!account.isAdmin.value) return
  try {
    ;[people.value, invites.value] = await Promise.all([account.listUsers(), account.listInvites()])
  } catch (err) {
    adminError.value = err.message
  }
}

async function setRole(person, role) {
  adminError.value = ''
  try {
    Object.assign(person, await account.updateUser(person.id, { role }))
  } catch (err) {
    adminError.value = err.message
    await loadAdmin()
  }
}

async function toggleDisabled(person) {
  adminError.value = ''
  const turningOff = !person.disabled
  if (turningOff && !confirm(`Switch off ${person.username}'s account? They'll be logged out everywhere.`)) return
  try {
    Object.assign(person, await account.updateUser(person.id, { disabled: turningOff }))
  } catch (err) {
    adminError.value = err.message
  }
}

const resetFor = ref(null) // { username, password }

async function resetPassword(person) {
  adminError.value = ''
  if (!confirm(`Reset ${person.username}'s password? They'll be logged out everywhere.`)) return
  try {
    resetFor.value = { username: person.username, password: await account.resetPassword(person.id) }
  } catch (err) {
    adminError.value = err.message
  }
}

async function makeInvite() {
  adminError.value = ''
  copied.value = false
  try {
    const inv = await account.createInvite(newRole.value, newLabel.value.trim())
    madeInvite.value = { ...inv, link: `${location.origin}/?invite=${encodeURIComponent(inv.code)}` }
    newLabel.value = ''
    invites.value = await account.listInvites()
  } catch (err) {
    adminError.value = err.message
  }
}

async function shareInvite() {
  const { link, role } = madeInvite.value
  const text = `You're invited to KD Translate as ${ROLE_LABELS[role].toLowerCase()}. Open this link to make your account (it works once, for 7 days):`
  if (navigator.share) {
    try {
      await navigator.share({ title: 'KD Translate invite', text, url: link })
      return
    } catch {
      // Cancelled or unavailable: fall through to copying.
    }
  }
  try {
    await navigator.clipboard.writeText(link)
    copied.value = true
  } catch {
    copied.value = false
  }
}

async function revoke(inv) {
  try {
    await account.revokeInvite(inv.id)
    invites.value = invites.value.filter((i) => i.id !== inv.id)
  } catch (err) {
    adminError.value = err.message
  }
}

const daysLeft = (ts) => Math.max(1, Math.ceil((ts * 1000 - Date.now()) / 86400000))

onMounted(loadAdmin)
watch(() => account.isAdmin.value, loadAdmin)
</script>

<template>
  <div class="view">
    <header class="view-header">
      <button class="back-btn" @click="emit('back')" aria-label="Back">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M19 12H5M12 19l-7-7 7-7" />
        </svg>
      </button>
      <h2 class="view-title">Account</h2>
    </header>

    <!-- ===================================================== logged out -->
    <template v-if="!account.user.value">
      <p class="hint">
        You don't need an account to translate. With one, your history, saved words and phrases follow you to any
        phone you log in on.
      </p>

      <div v-if="!account.setupNeeded.value" class="tabs" role="tablist">
        <button class="tab" :class="{ on: mode === 'login' }" role="tab" @click="mode = 'login'">Log in</button>
        <button class="tab" :class="{ on: mode === 'join' }" role="tab" @click="mode = 'join'">I have an invite</button>
      </div>
      <div v-else class="setup-note">
        <strong>Set up the first admin account.</strong>
        Enter the PIN from the server's .env (ADMIN_PIN). After this, the PIN no longer opens the glossary; editor
        and admin accounts do.
      </div>

      <form class="form" @submit.prevent="submit">
        <input
          v-if="account.setupNeeded.value"
          v-model="pin"
          type="password"
          inputmode="numeric"
          autocomplete="off"
          placeholder="ADMIN_PIN"
        />
        <input
          v-else-if="mode === 'join'"
          v-model="code"
          autocomplete="off"
          autocapitalize="off"
          spellcheck="false"
          placeholder="Invite code"
        />
        <input
          v-model="username"
          autocomplete="username"
          autocapitalize="off"
          spellcheck="false"
          placeholder="Username"
        />
        <input
          v-model="password"
          type="password"
          :autocomplete="mode === 'login' && !account.setupNeeded.value ? 'current-password' : 'new-password'"
          placeholder="Password"
        />
        <p v-if="mode === 'join' || account.setupNeeded.value" class="hint small">
          Usernames: 3–32 letters, numbers, dots, dashes or underscores. Passwords: at least 8 characters.
        </p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="primary" :disabled="!canSubmit || busy">
          {{ busy ? 'One moment…' : account.setupNeeded.value ? 'Create admin account' : mode === 'join' ? 'Create account' : 'Log in' }}
        </button>
      </form>
      <p v-if="!account.setupNeeded.value && mode === 'login'" class="hint small center">
        Forgot your password? Ask an admin to reset it.
      </p>
    </template>

    <!-- ====================================================== logged in -->
    <template v-else>
      <div class="me">
        <div class="avatar" aria-hidden="true">{{ account.user.value.username.slice(0, 1).toUpperCase() }}</div>
        <div class="me-text">
          <p class="me-name">{{ account.user.value.username }}</p>
          <p class="me-role">{{ ROLE_LABELS[account.user.value.role] }} · {{ ROLE_HINTS[account.user.value.role] }}</p>
        </div>
      </div>
      <p v-if="moved" class="ok">Moved {{ moved }} item{{ moved === 1 ? '' : 's' }} of this phone's history into your account.</p>
      <p class="hint">Your history, saved words and phrases are kept with your account. The glossary is shared by everyone.</p>

      <div class="actions">
        <button class="ghost" @click="pwOpen = !pwOpen">Change password</button>
        <button class="ghost" @click="account.logOut()">Log out</button>
      </div>
      <p v-if="pwMessage" class="ok">{{ pwMessage }}</p>

      <form v-if="pwOpen" class="form" @submit.prevent="changePassword">
        <input v-model="pwCurrent" type="password" autocomplete="current-password" placeholder="Current password" />
        <input v-model="pwNew" type="password" autocomplete="new-password" placeholder="New password (8+ characters)" />
        <p v-if="pwError" class="error" role="alert">{{ pwError }}</p>
        <button class="primary" :disabled="!pwCurrent || pwNew.length < 8">Save new password</button>
      </form>

      <!-- ---------------------------------------------------- admin -->
      <section v-if="account.isAdmin.value" class="admin">
        <h3>Invite someone</h3>
        <div class="invite-row">
          <input v-model="newLabel" placeholder="Who is it for? (optional)" maxlength="60" />
          <select v-model="newRole" aria-label="Role">
            <option v-for="(label, role) in ROLE_LABELS" :key="role" :value="role">{{ label }}</option>
          </select>
        </div>
        <p class="hint small">{{ ROLE_HINTS[newRole] }}</p>
        <button class="primary" @click="makeInvite">Make invite link</button>

        <div v-if="madeInvite" class="made">
          <p class="made-title">
            Invite for {{ madeInvite.label || 'someone' }} as {{ ROLE_LABELS[madeInvite.role].toLowerCase() }}. It works
            once, for 7 days. Send it now: it won't be shown again.
          </p>
          <code class="code">{{ madeInvite.link }}</code>
          <p class="hint small">Code: <strong>{{ madeInvite.code }}</strong></p>
          <button class="primary" @click="shareInvite">{{ copied ? 'Link copied' : 'Share link' }}</button>
        </div>

        <template v-if="invites.length">
          <h3>Waiting to be used</h3>
          <ul class="list">
            <li v-for="inv in invites" :key="inv.id" class="item">
              <span class="item-main">{{ inv.label || 'Invite' }} · {{ ROLE_LABELS[inv.role] }}</span>
              <span class="item-sub">{{ daysLeft(inv.expires_at) }} day{{ daysLeft(inv.expires_at) === 1 ? '' : 's' }} left</span>
              <button class="link-btn" @click="revoke(inv)">Cancel</button>
            </li>
          </ul>
        </template>

        <h3>People</h3>
        <ul class="list">
          <li v-for="p in people" :key="p.id" class="item" :class="{ off: p.disabled }">
            <span class="item-main">
              {{ p.username }}<span v-if="p.id === account.user.value.id" class="you"> (you)</span>
              <span v-if="p.disabled" class="item-sub"> · switched off</span>
            </span>
            <select :value="p.role" aria-label="Role" @change="setRole(p, $event.target.value)">
              <option v-for="(label, role) in ROLE_LABELS" :key="role" :value="role">{{ label }}</option>
            </select>
            <template v-if="p.id !== account.user.value.id">
              <button class="link-btn" @click="resetPassword(p)">Reset password</button>
              <button class="link-btn" @click="toggleDisabled(p)">{{ p.disabled ? 'Switch on' : 'Switch off' }}</button>
            </template>
          </li>
        </ul>
        <div v-if="resetFor" class="made">
          <p class="made-title">
            Temporary password for <strong>{{ resetFor.username }}</strong>. Give it to them and ask them to change it
            under Account after logging in. It won't be shown again.
          </p>
          <code class="code">{{ resetFor.password }}</code>
          <button class="ghost" @click="resetFor = null">Done</button>
        </div>
        <p v-if="adminError" class="error" role="alert">{{ adminError }}</p>
      </section>

      <!-- --------------------------------------------- delete account -->
      <div class="danger-zone">
        <button v-if="!deleteOpen" class="link-btn danger-link" @click="deleteOpen = true">Delete my account…</button>
        <form v-else class="form" @submit.prevent="deleteAccount">
          <p class="hint">
            Deletes your account, history, transcripts, recordings, saved words and phrases. Enter your password to
            confirm.
          </p>
          <input v-model="deletePassword" type="password" autocomplete="current-password" placeholder="Password" />
          <p v-if="deleteError" class="error" role="alert">{{ deleteError }}</p>
          <div class="actions">
            <button type="button" class="ghost" @click="deleteOpen = false">Cancel</button>
            <button class="danger" :disabled="!deletePassword">Delete account</button>
          </div>
        </form>
      </div>
    </template>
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
  padding: 14px 0;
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

.hint {
  color: var(--text-muted);
  font-size: 13.5px;
  line-height: 1.5;
  margin: 0 0 12px;
}

.hint.small {
  font-size: 12.5px;
  margin: 0;
}

.hint.center {
  text-align: center;
  margin-top: 14px;
}

.setup-note {
  background: var(--accent-glow);
  border: 1px solid var(--accent);
  border-radius: 12px;
  padding: 12px 14px;
  font-size: 13.5px;
  line-height: 1.5;
  margin-bottom: 12px;
}

.setup-note strong {
  display: block;
  color: var(--accent);
}

.tabs {
  display: flex;
  gap: 4px;
  padding: 4px;
  background: var(--pill);
  border-radius: 999px;
  margin-bottom: 12px;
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

.form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 10px;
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
  flex: 1;
  background: none;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px 14px;
  color: var(--text);
  font-size: 14.5px;
  cursor: pointer;
}

.danger {
  border-color: var(--danger);
  color: var(--danger);
  font-weight: 600;
}

.danger:disabled {
  opacity: 0.55;
}

.error {
  color: var(--danger);
  font-size: 14px;
  margin: 0;
}

.ok {
  color: var(--accent);
  font-size: 13.5px;
  margin: 0 0 12px;
}

.me {
  display: flex;
  align-items: center;
  gap: 14px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 14px 16px;
  margin-bottom: 12px;
}

.avatar {
  width: 44px;
  height: 44px;
  border-radius: 999px;
  background: var(--accent-glow);
  color: var(--accent);
  display: grid;
  place-items: center;
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 700;
  flex-shrink: 0;
}

.me-text {
  min-width: 0;
}

.me-name {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.me-role {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--text-muted);
}

.actions {
  display: flex;
  gap: 10px;
  margin-bottom: 12px;
}

.admin {
  display: flex;
  flex-direction: column;
  gap: 10px;
  border-top: 1px solid var(--border);
  margin-top: 8px;
  padding-top: 6px;
}

h3 {
  margin: 14px 0 0;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--accent);
}

.invite-row {
  display: flex;
  gap: 8px;
}

.invite-row select {
  width: auto;
  flex-shrink: 0;
}

.made {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: var(--surface);
  border: 1px solid var(--accent);
  border-radius: 14px;
  padding: 12px 14px;
}

.made-title {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.5;
}

.code {
  font-size: 13px;
  overflow-wrap: anywhere;
  background: var(--pill);
  border-radius: 8px;
  padding: 8px 10px;
}

.list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.item {
  display: flex;
  align-items: center;
  gap: 10px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 8px 8px 8px 14px;
}

.item.off {
  opacity: 0.6;
}

.item-main {
  flex: 1;
  min-width: 0;
  font-size: 14.5px;
  overflow-wrap: anywhere;
}

.item-sub,
.you {
  color: var(--text-muted);
  font-size: 13px;
}

.item {
  flex-wrap: wrap;
}

.item select {
  width: auto;
  padding: 7px 10px;
  font-size: 14px;
}

.link-btn {
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: 13.5px;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
  padding: 6px;
  flex-shrink: 0;
}

.danger-zone {
  margin-top: 28px;
  border-top: 1px solid var(--border);
  padding-top: 14px;
}

.danger-link {
  color: var(--danger);
  padding: 6px 0;
}
</style>
