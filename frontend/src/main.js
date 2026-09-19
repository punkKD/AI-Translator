import { createApp } from 'vue'
import App from './App.vue'
import './style.css'
// Side-effect import: applies the saved/system theme to <html> immediately,
// before the app renders anything -- avoids a flash of the wrong theme.
import './composables/useTheme'

createApp(App).mount('#app')
