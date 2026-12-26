import { createPinia } from 'pinia'
import { createApp } from 'vue'

import '@/assets/main.css'

import 'vue-sonner/style.css'

import App from './App.vue'
import { i18n, restoreLocale } from './i18n'
import router from './router'
import { bindTabSession } from '@/api/session'
import { useUserStore } from '@/stores/user'

void restoreLocale().then(() => {
  const pinia = createPinia()
  const application = createApp(App).use(pinia)
  const user = useUserStore(pinia)
  bindTabSession(user.token, () => {
    // Keep stale private content inaccessible while the browser reloads.
    // Pagehide still runs so a draft can flush under its captured old identity.
    // Dialogs and popovers may be teleported outside #app.
    document.body.inert = true
    document.body.style.visibility = 'hidden'
    window.location.reload()
  })
  application.use(router).use(i18n).mount('#app')
})
