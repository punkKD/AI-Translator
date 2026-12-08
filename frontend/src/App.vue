<script setup>
import { ref, computed } from 'vue'
import HomeView from './views/HomeView.vue'
import TextTranslateView from './views/TextTranslateView.vue'
import RealtimeView from './views/RealtimeView.vue'
import ImageTranslateView from './views/ImageTranslateView.vue'
import MenuBrowserView from './views/MenuBrowserView.vue'
import TextHistoryView from './views/TextHistoryView.vue'
import RealtimeHistoryView from './views/RealtimeHistoryView.vue'
import { useTranslate } from './composables/useTranslate'
import { pushLayer, goBack } from './composables/useBackNavigation'

// One shared translate state instance, passed into whichever view is active.
// This keeps the selected languages consistent as you move between screens.
const t = useTranslate()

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

function openHistory(from) {
  navigate(from === 'text' ? 'text-history' : 'realtime-history')
}

// On-screen back arrows behave exactly like the device Back button.
function back() {
  goBack(() => {
    viewStack.value = ['home']
    handoffText.value = ''
  })
}
</script>

<template>
  <div class="app">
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
  </div>
</template>

<style scoped>
.app {
  max-width: 480px;
  margin: 0 auto;
  padding: 0 20px;
  min-height: 100dvh;
}
</style>
