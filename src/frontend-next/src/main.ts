import { createPinia } from 'pinia'
import { createApp } from 'vue'

import '@/assets/main.css'

import 'vue-sonner/style.css'

import App from './App.vue'
import { i18n, restoreLocale } from './i18n'
import router from './router'

void restoreLocale().then(() => {
  createApp(App).use(createPinia()).use(router).use(i18n).mount('#app')
})
