<template>
  <div class="stats-grid">
    <!-- Matches Card -->
    <div class="stat-card">
      <span class="stat-label">СОПОСТАВЛЕНИЙ</span>
      <div class="stat-main">
        <span class="stat-value">{{ formatNumber(stats.total_matches) }}</span>
        <span v-if="stats.today_matches > 0" class="stat-today">
          +{{ stats.today_matches }} (за сегодня)
        </span>
      </div>
      <p class="stat-desc">Сопоставлений Вами проведено с начала работы на сервисе</p>
    </div>

    <!-- Storage Card -->
    <div class="stat-card">
      <span class="stat-label">ХРАНИЛИЩЕ</span>
      <div class="stat-main">
        <span class="stat-value">{{ formatBytes(stats.storage_used) }}</span>
        <span class="stat-total">/ {{ formatBytes(stats.storage_total) }}</span>
      </div>
      <div class="storage-bar">
        <div class="storage-fill" :style="{ width: storagePercent + '%' }"></div>
      </div>
    </div>

    <!-- Nodes Card -->
    <div class="stat-card stat-card-dark">
      <span class="stat-label stat-label-accent">АКТИВНЫЕ УЗЛЫ</span>
      <div class="nodes-visual">
        <div v-for="i in 12" :key="i" class="node-bar" :class="{ active: i <= 12 }"></div>
      </div>
      <p class="stat-desc-light">Все 12 узлов кластера работают в штатном температурном режиме.</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { getDashboardStats, type DashboardStats } from '../api/client'

const stats = ref<DashboardStats>({
  total_matches: 0,
  today_matches: 0,
  storage_used: 0,
  storage_total: 5 * 1024 * 1024 * 1024 * 1024,
})

const storagePercent = computed(() => {
  if (stats.value.storage_total === 0) return 0
  return Math.min(100, (stats.value.storage_used / stats.value.storage_total) * 100)
})

function formatNumber(n: number): string {
  return n.toLocaleString('ru-RU')
}

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  const i = Math.floor(Math.log(bytes) / Math.log(1024))
  const val = bytes / Math.pow(1024, i)
  return val.toFixed(val < 10 ? 1 : 0) + ' ' + units[i]
}

onMounted(async () => {
  try {
    const { data } = await getDashboardStats()
    stats.value = data
  } catch (e) {
    console.error('Failed to fetch stats', e)
  }
})
</script>

<style scoped>
.stats-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1.5rem;
  margin-top: 2rem;
}

.stat-card {
  background: #fff;
  border-radius: 16px;
  padding: 1.5rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
}

.stat-card-dark {
  background: #1a1a1a;
}

.stat-label {
  display: block;
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: #888;
  margin-bottom: 0.75rem;
}

.stat-label-accent {
  color: #fed208;
}

.stat-main {
  display: flex;
  align-items: baseline;
  gap: 0.75rem;
  margin-bottom: 0.5rem;
}

.stat-value {
  font-size: 2.5rem;
  font-weight: 700;
  color: #1a1a1a;
  line-height: 1;
}

.stat-card-dark .stat-value {
  color: #fff;
}

.stat-today {
  font-size: 0.9rem;
  font-weight: 600;
  color: #22c55e;
}

.stat-total {
  font-size: 1.25rem;
  font-weight: 500;
  color: #888;
}

.stat-desc {
  font-size: 0.8rem;
  color: #888;
  margin: 0;
  line-height: 1.4;
}

.stat-desc-light {
  font-size: 0.8rem;
  color: #aaa;
  margin: 0;
  line-height: 1.4;
}

/* Storage bar */
.storage-bar {
  height: 6px;
  background: #eee;
  border-radius: 3px;
  margin-top: 0.5rem;
  overflow: hidden;
}

.storage-fill {
  height: 100%;
  background: #1a1a1a;
  border-radius: 3px;
  transition: width 0.3s ease;
}

/* Nodes visualization */
.nodes-visual {
  display: flex;
  gap: 4px;
  margin: 1rem 0;
}

.node-bar {
  width: 8px;
  height: 48px;
  background: #333;
  border-radius: 2px;
}

.node-bar.active {
  background: #fed208;
}

.node-bar:nth-child(odd).active {
  height: 36px;
  align-self: flex-end;
}
</style>
