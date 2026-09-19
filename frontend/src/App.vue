<script setup>
import { ref } from 'vue'
import HomeView from './views/HomeView.vue'
import TextTranslateView from './views/TextTranslateView.vue'
import RealtimeView from './views/RealtimeView.vue'
import TextHistoryView from './views/TextHistoryView.vue'
import RealtimeHistoryView from './views/RealtimeHistoryView.vue'
import { useTranslate } from './composables/useTranslate'

// One shared translate state instance, passed into whichever view is active.
// This keeps the selected languages consistent as you move between screens.
const t = useTranslate()

const currentView = ref('home')
const handoffText = ref('')
// Which screen a history page should return to on "back" -- 'text' or
// 'realtime' -- rather than always dropping back to Home.
const historyReturnTo = ref('home')

function navigate(view, text = '') {
  handoffText.value = text
  currentView.value = view
}

function openHistory(from) {
  historyReturnTo.value = from
  currentView.value = from === 'text' ? 'text-history' : 'realtime-history'
}

function goHome() {
  currentView.value = 'home'
  handoffText.value = ''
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
      @back="goHome"
      @navigate="navigate"
      @open-history="openHistory('text')"
    />

    <RealtimeView
      v-else-if="currentView === 'realtime'"
      :t="t"
      @back="goHome"
      @open-history="openHistory('realtime')"
    />

    <TextHistoryView
      v-else-if="currentView === 'text-history'"
      @back="currentView = historyReturnTo"
      @reuse="navigate('text', $event)"
    />

    <RealtimeHistoryView
      v-else-if="currentView === 'realtime-history'"
      @back="currentView = historyReturnTo"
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
