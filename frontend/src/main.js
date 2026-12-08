import { createApp } from 'vue'
import App from './App.vue'
import './style.css'
// Side-effect import: applies the saved/system theme to <html> immediately,
// before the app renders anything -- avoids a flash of the wrong theme.
import './composables/useTheme'
import { installConnectionMonitor } from './composables/useConnection'

// Before anything renders: every request to the server goes through it.
installConnectionMonitor()

createApp(App).mount('#app')
