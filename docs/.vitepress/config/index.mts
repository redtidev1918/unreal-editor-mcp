// Project branding layered over the docsite-generated configuration.
import { defineConfig } from 'vitepress'
import managed from '../config.mts'

const name = 'Unreal Editor MCP'
const base = managed.base ?? '/'
const repo = 'https://github.com/redtidev1918/unreal-editor-mcp'

export default defineConfig({
  ...managed,
  title: name,
  head: [
    ...(managed.head ?? []).filter(([tag, attrs]) => tag !== 'link' || attrs.rel !== 'icon'),
    ['link', { rel: 'icon', type: 'image/svg+xml', href: base + 'logo.svg' }],
  ],
  themeConfig: {
    ...managed.themeConfig,
    logo: { src: '/logo.svg', alt: '' },
  },
  locales: {
    ...managed.locales,
    root: {
      ...managed.locales?.root,
      themeConfig: {
        ...managed.locales?.root?.themeConfig,
        nav: [
          { text: '文档', link: '/QUICKSTART' },
          { text: 'CLI', link: '/Reference/CLI' },
          { text: '下载', link: '/download' },
          { text: 'GitHub', link: repo },
        ],
      },
    },
    en: {
      ...managed.locales?.en,
      themeConfig: {
        ...managed.locales?.en?.themeConfig,
        nav: [
          { text: 'Docs', link: '/en/QUICKSTART' },
          { text: 'CLI', link: '/en/Reference/CLI' },
          { text: 'Download', link: '/en/download' },
          { text: 'GitHub', link: repo },
        ],
      },
    },
  },
})
