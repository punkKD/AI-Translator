<script setup>
import { computed, ref } from 'vue'
import FeatureCard from '../components/FeatureCard.vue'
import YourDataSheet from '../components/YourDataSheet.vue'
import { shortFor } from '../constants/languages'
import { useInstallPrompt } from '../composables/useInstallPrompt'
import { useTheme } from '../composables/useTheme'
import { useTravelMode } from '../composables/useTravelMode'
import { useAccount } from '../composables/useAccount'

const props = defineProps({
  sourceLang: { type: String, required: true },
  targetLang: { type: String, required: true },
})

const emit = defineEmits(['navigate', 'swap'])

const quickText = ref('')
const install = useInstallPrompt()
const iosDismissed = ref(false)
const { theme, toggle: toggleTheme } = useTheme()
const { travel, toggle: toggleTravel } = useTravelMode()
const showData = ref(false)
const account = useAccount()
// The glossary button: for editors and admins, or anyone before accounts are set up (PIN).
const showGlossary = computed(() => !travel.value && (account.canEditGlossary.value || account.setupNeeded.value))

function openText() {
  emit('navigate', 'text', quickText.value)
  quickText.value = ''
}
</script>

<template>
  <div class="home">
    <header class="top">
      <!-- Travel mode: hides the glossary-building tools (setting, Verify,
           glossary) for a plain tourist translator. -->
      <button
        class="travel-pill"
        :class="{ on: travel }"
        :aria-pressed="travel"
        @click="toggleTravel"
      >
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <rect x="4" y="7" width="16" height="13" rx="2" /><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M9 11v5M15 11v5" />
        </svg>
        Travel mode{{ travel ? ' on' : '' }}
      </button>
      <span class="top-gap"></span>
      <button v-if="showGlossary" class="icon-btn" @click="emit('navigate', 'glossary')" aria-label="Glossary">
        <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" />
          <path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H20v3H6.5A2.5 2.5 0 0 1 4 20.5zM9 7h7M9 11h5" />
        </svg>
      </button>
      <button
        class="icon-btn"
        @click="emit('navigate', 'account')"
        :aria-label="account.user.value ? `Account: ${account.user.value.username}` : 'Log in'"
      >
        <span v-if="account.user.value" class="initial">{{ account.user.value.username.slice(0, 1).toUpperCase() }}</span>
        <svg v-else viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" />
        </svg>
      </button>
      <button
        class="icon-btn"
        @click="toggleTheme"
        :aria-pressed="theme === 'light'"
        :aria-label="theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'"
      >
        <!-- Sun: shown when dark mode is active (tapping switches TO light) -->
        <svg v-if="theme === 'dark'" viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
          <circle cx="12" cy="12" r="4.2" />
          <path d="M12 2.5v2.4M12 19.1v2.4M4.6 4.6l1.7 1.7M17.7 17.7l1.7 1.7M2.5 12h2.4M19.1 12h2.4M4.6 19.4l1.7-1.7M17.7 6.3l1.7-1.7" />
        </svg>
        <!-- Moon: shown when light mode is active (tapping switches TO dark) -->
        <svg v-else viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a6.8 6.8 0 0 0 10.5 10.5z" />
        </svg>
      </button>
    </header>

    <h1 class="title"> <span style="font-style: Italic; font-size:16px;">Hopefully</span> Accurate Translate</h1>
    <p class="subtitle">Your reliable translation companion ;)</p>

    <!-- Android/desktop Chrome: a real install button beats waiting on
         the browser's own banner, which can take minutes to appear. -->
    <button v-if="install.canInstall.value" class="install-banner" @click="install.promptInstall">
      <span class="install-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 3v12m0 0l-4-4m4 4l4-4M5 21h14" />
        </svg>
      </span>
      Install app for offline-ready access
    </button>

    <!-- iOS never fires the install prompt event -- Safari only supports
         the manual Share > Add to Home Screen flow. -->
    <div v-else-if="install.isIOS.value && !install.isInstalled.value && !iosDismissed" class="install-banner ios">
      <span>
        Tap <strong>Share</strong> →
        <strong>Add to Home Screen</strong> to install
      </span>
      <button class="dismiss-btn" @click="iosDismissed = true" aria-label="Dismiss">✕</button>
    </div>

    <div class="quick-card" @click="emit('navigate', 'text')">
      <textarea
        v-model="quickText"
        class="quick-input"
        placeholder="Enter text to translate"
        rows="3"
        @keydown.enter.exact.prevent="openText"
      ></textarea>

      <div class="quick-footer">
        <button class="lang-chip" @click="emit('swap')" aria-label="Swap languages">
          <span>{{ shortFor(props.sourceLang) }}</span>
          <span class="arrows" aria-hidden="true">⇌</span>
          <span>{{ shortFor(props.targetLang) }}</span>
        </button>

        <button class="mic-btn" @click="emit('navigate', 'text')" aria-label="Voice input">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z" />
            <path d="M5 11a7 7 0 0 0 14 0" />
            <path d="M12 18v4" />
          </svg>
        </button>
      </div>
    </div>

    <div class="grid">
      <FeatureCard title="Camera" tint="blue"  @select="emit('navigate', 'image')">
        <template #icon>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 7V5h9v2M8.5 5v12M6 17h5" />
            <path d="M14 19l3.5-8 3.5 8M15.4 16.2h4.2" />
          </svg>
        </template>
      </FeatureCard>

      <FeatureCard title="Conversation" tint="green" @select="emit('navigate', 'conversation')">
        <template #icon>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 6a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2H8l-5 3z" />
            <path d="M18 9h1a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-1l-3 2v-2" />
          </svg>
        </template>
      </FeatureCard>

      <FeatureCard title="Real-time interpretation" tint="purple" @select="emit('navigate', 'realtime')">
        <template #icon>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <path d="M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4" />
          </svg>
        </template>
      </FeatureCard>

      <FeatureCard title="Documents" tint="cyan" @select="emit('navigate', 'document')">
        <template #icon>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
            <path d="M14 3v5h5M9 13h6M9 17h4" />
          </svg>
        </template>
      </FeatureCard>
    </div>

    <FeatureCard
      class="wide-card"
      title="Phrasebook"
      description="Phrases you've saved. Works offline, with read-aloud."
      tint="amber"
      wide
      @select="emit('navigate', 'phrasebook')"
    >
      <template #icon>
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z" />
          <path d="M5 17a3 3 0 0 1 3-3h11" />
        </svg>
      </template>
    </FeatureCard>

    <p class="ai-note">Translations are made by AI and can be wrong. Check anything important with a person.</p>
    <button class="data-link" @click="showData = true">Your data</button>

    <Teleport to="body">
      <YourDataSheet v-if="showData" @close="showData = false" />
    </Teleport>
  </div>
</template>

<style scoped>
.home {
  display: flex;
  flex-direction: column;
  padding: 8px 0 32px;
}

.top {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 14px;
  padding: 4px 0 10px;
}

.top-gap {
  flex: 1;
}

.travel-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--pill);
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.travel-pill.on {
  border-color: var(--accent);
  background: var(--accent-glow);
  color: var(--accent);
}

.icon-btn {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 4px;
  display: grid;
  place-items: center;
}

.initial {
  width: 26px;
  height: 26px;
  border-radius: 999px;
  background: var(--accent-glow);
  color: var(--accent);
  display: grid;
  place-items: center;
  font-family: var(--font-display);
  font-size: 14px;
  font-weight: 700;
}

.title {
  font-family: var(--font-display);
  font-size: 38px;
  font-weight: 700;
  letter-spacing: -0.03em;
  margin: 0;
  line-height: 1.05;
}

.subtitle {
  font-size: 15.5px;
  color: var(--text-muted);
  margin: 8px 0 0;
}

.install-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
  width: 100%;
  background: var(--pill);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 11px 14px;
  font-family: var(--font-body);
  font-size: 13.5px;
  font-weight: 500;
  color: var(--text);
  cursor: pointer;
  text-align: left;
}

.install-icon {
  color: var(--accent);
  flex-shrink: 0;
}

.install-banner.ios {
  justify-content: space-between;
  cursor: default;
  color: var(--text-muted);
}

.dismiss-btn {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  font-size: 13px;
  padding: 0 2px;
}

.quick-card {
  margin-top: 22px;
  background: var(--surface);
  border: 1.5px solid var(--accent);
  border-radius: 18px;
  padding: 16px 18px 14px;
  box-shadow: 0 0 0 4px var(--accent-glow);
}

.quick-input {
  width: 100%;
  background: transparent;
  border: none;
  resize: none;
  font-size: 18px;
  font-family: var(--font-body);
  color: var(--text);
  line-height: 1.5;
}

.quick-input::placeholder {
  color: var(--text-placeholder);
  font-weight: 500;
}

.quick-input:focus {
  outline: none;
}

.quick-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 10px;
}

.lang-chip {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  background: var(--pill);
  border: none;
  border-radius: 999px;
  padding: 9px 16px;
  font-family: var(--font-body);
  font-size: 13.5px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--text);
  cursor: pointer;
}

.arrows {
  color: var(--live);
  font-size: 15px;
}

.mic-btn {
  width: 40px;
  height: 40px;
  border-radius: 999px;
  border: none;
  background: var(--pill);
  color: var(--text);
  display: grid;
  place-items: center;
  cursor: pointer;
}

.mic-btn:active {
  background: var(--pill-active);
}

.grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 11px;
  margin-top: 18px;
}

.wide-card {
  margin-top: 11px;
}
.ai-note {
  margin: 18px 4px 0;
  text-align: center;
  font-size: 12px;
  color: var(--text-placeholder);
}

.data-link {
  align-self: center;
  margin-top: 6px;
  background: none;
  border: none;
  padding: 6px 10px;
  font-family: var(--font-body);
  font-size: 12.5px;
  color: var(--text-muted);
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
}
</style>
