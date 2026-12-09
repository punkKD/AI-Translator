<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import HomeView from './views/HomeView.vue'
import TextTranslateView from './views/TextTranslateView.vue'
import RealtimeView from './views/RealtimeView.vue'
import ImageTranslateView from './views/ImageTranslateView.vue'
import MenuBrowserView from './views/MenuBrowserView.vue'
import TextHistoryView from './views/TextHistoryView.vue'
import RealtimeHistoryView from './views/RealtimeHistoryView.vue'
import ConversationView from './views/ConversationView.vue'
import PhrasebookView from './views/PhrasebookView.vue'
import DocumentView from './views/DocumentView.vue'
import GlossaryView from './views/GlossaryView.vue'
import AccountView from './views/AccountView.vue'
import TabBar from './components/TabBar.vue'
import ShowOverlay from './components/ShowOverlay.vue'
import ConnectionBanner from './components/ConnectionBanner.vue'
import WordSheet from './components/WordSheet.vue'
import { glossaryDraft } from './composables/useGlossaryAdmin'
import { useTranslate } from './composables/useTranslate'
import { pushLayer, goBack } from './composables/useBackNavigation'
import { pinGeneral } from './composables/useTravelMode'

// One shared translate state instance, passed into whichever view is active.
// This keeps the selected languages consistent as you move between screens.
const t = useTranslate()
pinGeneral(t.context) // travel mode: always the General setting

// Screens visited, oldest first. Each screen opened on top of Home is a
// back-navigation layer, so the device Back button returns to the
// previous screen (e.g. History -> Text -> Home) instead of exiting.
const viewStack = ref(['home'])
const currentView = computed(() => viewStack.value[viewStack.value.length - 1])
const handoffText = ref('')

function navigate(view, text = '') {
  handoffText.value = text
  viewStack.value = [...viewStack.value, view]
  pushLayer(() => {
    viewStack.value = viewStack.value.slice(0, -1)
    handoffText.value = ''
  })
}

// Main screens get the bottom tab bar. Full-screen ones (Talk) and
// sub-screens (History, Glossary, ...) don't.
const TAB_VIEWS = ['home', 'text', 'image', 'phrasebook']
const showTabs = computed(() => TAB_VIEWS.includes(currentView.value))

// Tabs are siblings, not a stack: switching replaces the current tab
// screen, so the device Back button from any tab returns to Home.
function switchTab(view) {
  if (view === currentView.value) return
  if (view === 'home') {
    back()
  } else if (viewStack.value.length === 1) {
    navigate(view)
  } else {
    handoffText.value = ''
    viewStack.value = [...viewStack.value.slice(0, -1), view]
  }
}

function openHistory(from) {
  navigate(from === 'text' ? 'text-history' : 'realtime-history')
}

// Text shared into the app from another app (Android share sheet -> the
// installed PWA's share_target in vite.config.js) arrives as URL params.
const inviteCode = ref('')

onMounted(() => {
  const params = new URLSearchParams(location.search)
  // An invite link (?invite=CODE) opens the Account screen's sign-up form.
  if (params.get('invite')) {
    inviteCode.value = params.get('invite')
    history.replaceState(history.state, '', location.pathname)
    navigate('account')
    return
  }
  const shared = [params.get('title'), params.get('text'), params.get('url')]
    .filter((v, i, all) => v && all.indexOf(v) === i)
    .join('\n')
    .trim()
  if (!shared) return
  history.replaceState(history.state, '', location.pathname)
  t.sourceText.value = ''
  navigate('text', shared)
})

// "Add to glossary" from a tapped word anywhere in the app.
watch(glossaryDraft, (draft) => {
  if (draft && currentView.value !== 'glossary') navigate('glossary')
})

// On-screen back arrows behave exactly like the device Back button.
function back() {
  goBack(() => {
    viewStack.value = ['home']
    handoffText.value = ''
  })
}
</script>

<template>
  <div class="app" :class="{ 'with-tabs': showTabs }">
    <ConnectionBanner />

    <HomeView
      v-if="currentView === 'home'"
      :source-lang="t.sourceLang.value"
      :target-lang="t.targetLang.value"
      @navigate="navigate"
      @swap="t.swapLanguages"
    />

    <TextTranslateView
      v-else-if="currentView === 'text'"
      :t="t"
      :initial-text="handoffText"
      @back="back"
      @navigate="navigate"
      @open-history="openHistory('text')"
    />

    <RealtimeView
      v-else-if="currentView === 'realtime'"
      :t="t"
      @back="back"
      @open-history="openHistory('realtime')"
    />

    <ImageTranslateView
      v-else-if="currentView === 'image'"
      @back="back"
      @navigate="navigate"
    />

    <MenuBrowserView
      v-else-if="currentView === 'menu'"
      @back="back"
    />

    <TextHistoryView
      v-else-if="currentView === 'text-history'"
      @back="back"
      @reuse="navigate('text', $event)"
    />

    <RealtimeHistoryView
      v-else-if="currentView === 'realtime-history'"
      @back="back"
    />

    <ConversationView
      v-else-if="currentView === 'conversation'"
      :t="t"
      @back="back"
    />

    <PhrasebookView
      v-else-if="currentView === 'phrasebook'"
      @back="back"
      @reuse="navigate('text', $event)"
    />

    <DocumentView
      v-else-if="currentView === 'document'"
      :t="t"
      @back="back"
    />

    <GlossaryView
      v-else-if="currentView === 'glossary'"
      @back="back"
      @navigate="navigate"
    />

    <AccountView
      v-else-if="currentView === 'account'"
      :invite-code="inviteCode"
      @back="back"
    />

    <TabBar v-if="showTabs" :current="currentView" @select="switchTab" />
    <WordSheet />
    <ShowOverlay />
  </div>
</template>

<style scoped>
.app.with-tabs {
  /* Height of TabBar -- pinned bottom bars (Translate button) sit above it. */
  --tabbar-h: calc(62px + env(safe-area-inset-bottom));
  padding-bottom: var(--tabbar-h);
}

.app {
  max-width: 480px;
  margin: 0 auto;
  padding: 0 20px;
  min-height: 100dvh;
  box-sizing: border-box;
}
</style>
