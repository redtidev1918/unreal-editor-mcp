<script setup lang="ts">
import { useData, withBase } from 'vitepress'
import { computed, ref } from 'vue'

type Landing = {
  name: string
  status: string
  title: string
  description: string
  start: string
  startUrl: string
  repository: string
  copy: string
  copied: string
  copyCommand: string
  terminal: { command: string; output?: string }[]
  commands: { name: string; description: string; command: string; link: string }[]
  platform: string
  related: { name: string; link: string }
}

const { frontmatter } = useData()
const landing = computed(() => frontmatter.value.landing as Landing)
const copied = ref(false)

async function copyCommand() {
  try {
    await navigator.clipboard.writeText(landing.value.copyCommand)
    copied.value = true
  } catch {
    copied.value = false
  }
}
</script>

<template>
  <main class="command-home">
    <div class="command-hero">
      <div class="command-intro">
        <p class="command-status">{{ landing.status }}</p>
        <h1>{{ landing.name }}</h1>
        <p class="command-title">{{ landing.title }}</p>
        <p class="command-description">{{ landing.description }}</p>
        <div class="command-actions">
          <a class="command-primary" :href="withBase(landing.startUrl)">{{ landing.start }}</a>
          <a class="command-secondary" :href="landing.repository">GitHub <span aria-hidden="true">↗</span></a>
        </div>
      </div>

      <section class="command-terminal" aria-label="PowerShell">
        <div class="command-terminal-bar">
          <span>PowerShell</span>
          <button type="button" class="command-copy" @click="copyCommand" aria-live="polite">
            {{ copied ? landing.copied : landing.copy }}
          </button>
        </div>
        <div class="command-terminal-body">
          <div v-for="entry in landing.terminal" :key="entry.command" class="command-entry">
            <div class="command-input"><span aria-hidden="true">PS&gt;</span><code>{{ entry.command }}</code></div>
            <pre v-if="entry.output">{{ entry.output }}</pre>
          </div>
        </div>
      </section>
    </div>

    <ul class="command-list">
      <li v-for="item in landing.commands" :key="item.command">
        <a :href="withBase(item.link)">{{ item.name }}</a>
        <p>{{ item.description }}</p>
        <code>{{ item.command }}</code>
      </li>
    </ul>

    <footer class="command-meta">
      <span>{{ landing.platform }}</span>
      <a :href="landing.related.link">{{ landing.related.name }} <span aria-hidden="true">↗</span></a>
    </footer>
  </main>
</template>
