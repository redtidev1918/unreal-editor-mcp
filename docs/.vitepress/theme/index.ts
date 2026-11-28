import DefaultTheme from 'vitepress/theme'
import type { Theme } from 'vitepress'
import CommandHome from './CommandHome.vue'
import './brand.css'

export default {
  extends: DefaultTheme,
  enhanceApp({ app }) {
    app.component('CommandHome', CommandHome)
  },
} satisfies Theme
