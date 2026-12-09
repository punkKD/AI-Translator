import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { VitePWA } from 'vite-plugin-pwa'

// The dev proxy sends requests on as if they were made to :8000, so their
// Origin has to say :8000 too -- the backend refuses calls whose Origin is
// a different address than the one they were sent to.
function sameOrigin(proxy) {
  const rewrite = (proxyReq) => {
    if (proxyReq.getHeader('origin')) proxyReq.setHeader('origin', 'http://localhost:8000')
  }
  proxy.on('proxyReq', rewrite)
  proxy.on('proxyReqWs', rewrite)
}

export default defineConfig({
  plugins: [
    vue(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['pcm-processor.js', 'icons/apple-touch-icon.png'],
      manifest: {
        name: 'KD Translate',
        short_name: 'KD Translate',
        description: 'Translate text, images and live speech across languages.',
        theme_color: '#0e1713',
        background_color: '#0e1713',
        display: 'standalone',
        orientation: 'portrait',
        start_url: '/',
        scope: '/',
        // Lets the installed app appear in Android's share sheet: shared
        // text opens straight in the Text screen (read in App.vue).
        share_target: {
          action: '/',
          method: 'GET',
          params: { title: 'title', text: 'text', url: 'url' },
        },
        icons: [
          { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png' },
          {
            src: '/icons/icon-512-maskable.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      workbox: {
        // Never cache API calls - translations must always reach the server.
        navigateFallbackDenylist: [/^\/translate/, /^\/dishes/, /^\/detect-regions/],
        runtimeCaching: [
          {
            urlPattern: /^https:\/\/fonts\.(googleapis|gstatic)\.com\/.*/,
            handler: 'CacheFirst',
            options: {
              cacheName: 'google-fonts',
              expiration: { maxEntries: 20, maxAgeSeconds: 60 * 60 * 24 * 365 },
            },
          },
        ],
      },
    }),
  ],
  server: {
    host: true, // expose on the LAN so a phone can reach the dev server
    proxy: {
      // Forwards /translate/* to FastAPI on :8000.
      // ws:true is required for the /translate/realtime WebSocket upgrade.
      '/translate': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        ws: true,
        configure: sameOrigin,
      },
      // The menu-browser page's dish listing -- added later than
      // /translate and easy to miss here since it isn't under that
      // prefix. Without this, local dev 404s on it while production
      // (one container serving both API and built frontend) works fine.
      '/dishes': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        configure: sameOrigin,
      },
      // Same reasoning as /dishes above -- not under /translate, so
      // needs its own proxy entry or local dev 404s on it specifically.
      '/detect-regions': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        configure: sameOrigin,
      },
    },
  },
})
