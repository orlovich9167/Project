<template>
  <div>
    <div class="page-header">
      <div class="page-header-text">
        <span class="page-subtitle">УПРАВЛЕНИЕ ПРОЦЕССАМИ</span>
        <h1 class="page-title">Процессы обработки</h1>
      </div>
      <router-link to="/new/requirements" class="btn-new">
        <i class="pi pi-plus"></i>
        Новый запуск
      </router-link>
    </div>

    <div class="filters-row">
      <div class="filter-tabs" ref="filterTabsRef">
        <div class="filter-indicator" :style="indicatorStyle"></div>
        <button
          v-for="(tab, index) in filterTabs"
          :key="tab.value"
          :ref="el => tabRefs[index] = el as HTMLElement | null"
          class="filter-tab"
          :class="{ active: activeFilter === tab.value }"
          @click="activeFilter = tab.value"
        >
          {{ tab.label }}
        </button>
      </div>
      <div class="system-status">
        <div class="status-text">
          <span class="status-label">СТАТУС СИСТЕМЫ</span>
          <span class="status-value">Оптимальная работа</span>
        </div>
        <img src="../assets/status-check.svg" alt="" class="status-icon" />
      </div>
    </div>

    <div class="table-card">
      <table class="data-table">
        <thead>
          <tr>
            <th class="col-id sortable" @click="toggleSort">
              ID
              <i class="pi" :class="sortDir === 'desc' ? 'pi-arrow-down' : 'pi-arrow-up'"></i>
            </th>
            <th class="col-req">ТРЕБОВАНИЯ</th>
            <th class="col-pass">ПАСПОРТА</th>
            <th class="col-progress">ПРОГРЕСС</th>
            <th class="col-status">СТАТУС</th>
            <th class="col-time">ВРЕМЯ</th>
            <th class="col-actions">ДЕЙСТВИЯ</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading">
            <td colspan="7" class="loading-cell">
              <i class="pi pi-spin pi-spinner"></i> Загрузка...
            </td>
          </tr>
          <tr v-else-if="!filteredTasks.length">
            <td colspan="7" class="empty-cell">
              Нет запусков. Нажмите «Новый запуск» чтобы начать.
            </td>
          </tr>
          <tr v-for="task in paginatedTasks" :key="task.task_id" class="data-row">
            <td class="col-id">
              <span class="task-id">#PRC-{{ task.task_id }}</span>
            </td>
            <td class="col-req">
              <div class="file-badges">
                <span
                  v-for="badge in getRequirementBadges(task)"
                  :key="badge"
                  class="file-badge"
                >{{ badge }}</span>
              </div>
            </td>
            <td class="col-pass">
              <div class="passport-avatars">
                <template v-for="(initials, _) in [getPassportInitials(task)]" :key="0">
                  <div
                    v-for="(name, i) in initials.shown"
                    :key="i"
                    class="passport-avatar"
                    :style="{ zIndex: initials.shown.length - i }"
                  >{{ name }}</div>
                  <div v-if="initials.extra > 0" class="passport-avatar passport-extra">
                    +{{ initials.extra }}
                  </div>
                </template>
              </div>
            </td>
            <td class="col-progress">
              <div class="progress-cell">
                <div class="progress-bar-track">
                  <div
                    class="progress-bar-fill"
                    :class="progressColor(task)"
                    :style="{ width: task.progress + '%' }"
                  ></div>
                </div>
                <span class="progress-text">{{ task.progress }}%</span>
              </div>
            </td>
            <td class="col-status">
              <span class="status-badge" :class="'status-' + task.status">
                <span class="status-dot"></span>
                {{ statusLabel(task.status) }}
              </span>
            </td>
            <td class="col-time">
              <span class="time-text">{{ formatTime(task) }}</span>
            </td>
            <td class="col-actions">
              <div class="actions-cell">
                <router-link
                  v-if="task.status === 'completed' && task.report_path"
                  :to="'/report/' + task.task_id"
                  class="action-btn"
                  title="Просмотр"
                >
                  <i class="pi pi-image"></i>
                </router-link>
                <a
                  v-if="task.status === 'completed' && task.report_path"
                  :href="getReportUrl(task.task_id)"
                  class="action-btn"
                  title="Скачать"
                >
                  <i class="pi pi-download"></i>
                </a>
                <button
                  v-if="task.status === 'running'"
                  class="action-btn action-cancel"
                  title="Остановить"
                  @click="handleCancel(task.task_id)"
                >
                  <i class="pi pi-stop-circle"></i>
                </button>
                <button
                  v-if="task.status === 'error'"
                  class="action-btn action-error"
                  title="Подробности ошибки"
                  @click="showError(task.error || '')"
                >
                  <i class="pi pi-exclamation-circle"></i>
                </button>
                <a
                  class="action-btn"
                  :href="task.langfuse_trace_url ?? undefined"
                  target="_blank"
                  title="Лог"
                >
                  <i class="pi pi-external-link"></i>
                </a>
                <button
                  v-if="task.status === 'error'"
                  class="action-btn"
                  title="Повторить"
                >
                  <i class="pi pi-refresh"></i>
                </button>
                <button
                  v-if="task.status === 'cancelled'"
                  class="action-btn"
                  title="История"
                >
                  <i class="pi pi-history"></i>
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>

      <div v-if="filteredTasks.length > 0" class="table-footer">
        <span class="pagination-info">
          Показано {{ paginationStart }}–{{ paginationEnd }} из {{ filteredTasks.length }} результатов
        </span>
        <div class="pagination-buttons">
          <button class="page-btn" :disabled="currentPage === 1" @click="currentPage--">
            <i class="pi pi-chevron-left"></i>
          </button>
          <button
            v-for="p in totalPages"
            :key="p"
            class="page-btn"
            :class="{ active: currentPage === p }"
            @click="currentPage = p"
          >{{ p }}</button>
          <button class="page-btn" :disabled="currentPage === totalPages" @click="currentPage++">
            <i class="pi pi-chevron-right"></i>
          </button>
        </div>
      </div>
    </div>

    <Dialog v-model:visible="errorDialogVisible" header="Ошибка" modal :style="{ width: '500px' }">
      <p class="error-dialog-text">{{ errorDialogText }}</p>
    </Dialog>

    <DashboardStats />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, nextTick } from 'vue'
import Dialog from 'primevue/dialog'
import DashboardStats from '../components/DashboardStats.vue'
import { useDashboard } from '../composables/useDashboard'
import { getReportUrl } from '../api/client'

const { tasks, loading, cancelTask } = useDashboard()

const activeFilter = ref('all')
const currentPage = ref(1)
const perPage = 4
const sortDir = ref<'asc' | 'desc'>('desc')

function toggleSort() {
  sortDir.value = sortDir.value === 'desc' ? 'asc' : 'desc'
}

// Tab indicator animation
const filterTabsRef = ref<HTMLElement | null>(null)
const tabRefs = ref<(HTMLElement | null)[]>([])
const indicatorStyle = ref({ left: '0px', width: '0px' })

function updateIndicator() {
  const activeIndex = filterTabs.findIndex(t => t.value === activeFilter.value)
  const activeTab = tabRefs.value[activeIndex]
  if (activeTab && filterTabsRef.value) {
    const containerRect = filterTabsRef.value.getBoundingClientRect()
    const tabRect = activeTab.getBoundingClientRect()
    indicatorStyle.value = {
      left: `${tabRect.left - containerRect.left}px`,
      width: `${tabRect.width}px`
    }
  }
}

watch(activeFilter, () => nextTick(updateIndicator))
onMounted(() => nextTick(updateIndicator))

const filterTabs = [
  { label: 'Все', value: 'all' },
  { label: 'В работе', value: 'running' },
  { label: 'Завершённые', value: 'completed' },
  { label: 'Ошибки', value: 'error' },
]

const filteredTasks = computed(() => {
  let result = tasks.value
  if (activeFilter.value !== 'all') {
    result = result.filter(t => {
      if (activeFilter.value === 'running') return t.status === 'running' || t.status === 'pending'
      return t.status === activeFilter.value
    })
  }
  return [...result].sort((a, b) => {
    return sortDir.value === 'desc' ? b.task_id - a.task_id : a.task_id - b.task_id
  })
})

const totalPages = computed(() => Math.max(1, Math.ceil(filteredTasks.value.length / perPage)))

const paginatedTasks = computed(() => {
  const start = (currentPage.value - 1) * perPage
  return filteredTasks.value.slice(start, start + perPage)
})

const paginationStart = computed(() => (currentPage.value - 1) * perPage + 1)
const paginationEnd = computed(() => Math.min(currentPage.value * perPage, filteredTasks.value.length))

const errorDialogVisible = ref(false)
const errorDialogText = ref('')

function showError(error: string) {
  errorDialogText.value = error
  errorDialogVisible.value = true
}


async function handleCancel(taskId: number) {
  if (confirm('Остановить обработку?')) {
    await cancelTask(taskId)
  }
}

function statusLabel(s: string) {
  return ({ pending: 'Ожидание', running: 'Обработка', completed: 'Успешно', error: 'Ошибка', cancelled: 'Отменено' } as Record<string, string>)[s] || s
}

function progressColor(task: { status: string }) {
  if (task.status === 'completed') return 'fill-success'
  if (task.status === 'error') return 'fill-error'
  if (task.status === 'cancelled') return 'fill-cancelled'
  return 'fill-active'
}

function getRequirementBadges(task: { requirements_type: string; requirements_name: string }) {
  const badges: string[] = []
  const ext = task.requirements_name?.split('.').pop()?.toUpperCase()
  if (ext) badges.push(ext)
  if (task.requirements_type?.toUpperCase() !== ext) {
    badges.push(task.requirements_type?.toUpperCase())
  }
  return badges.filter(Boolean)
}

function getPassportInitials(task: { passport_names: string[]; passport_count: number }) {
  const names = task.passport_names || []
  const shown = names.slice(0, 2).map(name => {
    const parts = name.replace(/\.[^.]+$/, '').split(/[\s_-]+/)
    return parts.map(p => p[0]?.toUpperCase()).join('').slice(0, 2)
  })
  const extra = Math.max(0, task.passport_count - 2)
  return { shown, extra }
}

function formatTime(task: { duration_seconds: number | null; created_at: string; finished_at: string | null; status: string }) {
  let seconds = task.duration_seconds
  if (seconds == null || seconds <= 0) {
    if (task.finished_at && task.created_at) {
      seconds = (new Date(task.finished_at).getTime() - new Date(task.created_at).getTime()) / 1000
    } else if (task.status === 'running' || task.status === 'pending') {
      seconds = (Date.now() - new Date(task.created_at).getTime()) / 1000
    }
  }
  if (seconds == null || seconds <= 0) return '\u2014'
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = Math.floor(seconds % 60)
  if (h > 0) return `${h} ч. ${m} мин.`
  if (m > 0) return `${m} мин. ${s} сек.`
  return `${s} сек.`
}
</script>

<style scoped>
/* Header */
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 1.5rem;
}

.page-subtitle {
  display: block;
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: #b8960a;
  margin-bottom: 0.25rem;
}

.page-title {
  font-size: 1.75rem;
  font-weight: 700;
  color: #1a1a1a;
  margin: 0;
}

.btn-new {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  background: #fed208;
  color: #705D00;
  border: none;
  border-radius: 6px;
  height: 48px;
  padding: 0 1.25rem;
  font-size: 0.9rem;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
  transition: background 0.2s;
}

.btn-new:hover {
  background: #e6be00;
}

/* Filters */
.filters-row {
  display: flex;
  justify-content: space-between;
  align-items: stretch;
  gap: 1rem;
  margin-bottom: 1.5rem;
}

.filter-tabs {
  position: relative;
  display: flex;
  align-items: stretch;
  background: #f0f0f0;
  border-radius: 8px;
  padding: 4px 0.3rem;
  gap: 0;
  flex: 1;
}

.filter-indicator {
  position: absolute;
  top: 4px;
  bottom: 4px;
  background: #fff;
  border-radius: 6px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
  transition: left 0.25s ease, width 0.25s ease;
  z-index: 0;
}

.filter-tab {
  position: relative;
  z-index: 1;
  background: none;
  border: none;
  padding: 0.6rem 1.75rem;
  font-size: 0.9rem;
  color: #999;
  cursor: pointer;
  border-radius: 6px;
  font-weight: 400;
  transition: color 0.2s, font-weight 0.2s;
}

.filter-tab.active {
  color: #1a1a1a;
  font-weight: 700;
}

.filter-tab:hover:not(.active) {
  color: #555;
}

.system-status {
  display: flex;
  align-items: center;
  gap: 1rem;
  background: #fef9e7;
  border-left: 4px solid #fed208;
  border-radius: 0 8px 8px 0;
  padding: 1rem 1.5rem 1rem 1.25rem;
}

.status-text {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}

.status-label {
  font-size: 0.65rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: #705d00;
}

.status-value {
  font-size: 1rem;
  font-weight: 600;
  color: #1a1a1a;
}

.status-icon {
  width: 24px;
  height: 24px;
  flex-shrink: 0;
}

/* Table */
.table-card {
  background: #fff;
  border-radius: 16px;
  overflow: hidden;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
}

.data-table thead th {
  background: #fafafa;
  padding: 0.85rem 1rem;
  text-align: left;
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: #888;
  border-bottom: 1px solid #f0f0f0;
}

.data-table tbody td {
  padding: 1rem;
  vertical-align: middle;
  border-bottom: 1px solid #f5f5f5;
  height: 78px;
  box-sizing: border-box;
}

.data-row:last-child td {
  border-bottom: none;
}

.col-id { width: 90px; }
.col-req { width: 120px; }
.col-pass { width: 140px; }
.col-progress { width: 160px; }
.col-status { width: 130px; }
.col-time { width: 100px; }
.col-actions { width: 90px; text-align: right; }

.sortable {
  cursor: pointer;
  user-select: none;
}

.sortable .pi {
  margin-left: 0.35rem;
  vertical-align: middle;
}

.sortable:hover {
  color: #555;
}

.sortable .pi {
  font-size: 0.6rem;
}

.data-table thead .col-actions {
  text-align: right;
}

/* Task ID */
.task-id {
  font-family: 'SF Mono', 'Fira Code', monospace;
  font-size: 0.85rem;
  color: #555;
}

/* File badges */
.file-badges {
  display: flex;
  gap: 0.35rem;
  flex-wrap: wrap;
}

.file-badge {
  background: #f0f0f0;
  color: #555;
  font-size: 0.7rem;
  font-weight: 600;
  padding: 0.2rem 0.5rem;
  border-radius: 2px;
  letter-spacing: 0.03em;
}

/* Passport avatars */
.passport-avatars {
  display: flex;
  align-items: center;
}

.passport-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: #f5f5f5;
  border: 1.5px solid #e0e0e0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.6rem;
  font-weight: 700;
  color: #555;
  margin-left: -6px;
}

.passport-avatar:first-child {
  margin-left: 0;
}

.passport-extra {
  background: #f0f0f0;
  color: #888;
  font-size: 0.65rem;
}

/* Progress */
.progress-cell {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}

.progress-bar-track {
  height: 6px;
  background: #eee;
  border-radius: 12px;
  overflow: hidden;
}

.progress-bar-fill {
  height: 100%;
  border-radius: 12px;
  transition: width 0.3s ease;
}

.fill-success { background: #fed208; }
.fill-error { background: #f87171; }
.fill-cancelled { background: #ccc; }
.fill-active { background: #fed208; }

.progress-text {
  font-size: 0.75rem;
  color: #555;
  font-weight: 500;
}

/* Status badge */
.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.3rem 0.75rem;
  border-radius: 12px;
  font-size: 0.8rem;
  font-weight: 600;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.status-completed {
  background: #ecfdf5;
}
.status-completed .status-dot { background: #22c55e; }
.status-completed { color: #16a34a; }

.status-error {
  background: #fef2f2;
}
.status-error .status-dot { background: #ef4444; }
.status-error { color: #dc2626; }

.status-cancelled {
  background: #f5f5f5;
}
.status-cancelled .status-dot { background: #aaa; }
.status-cancelled { color: #888; }

.status-running {
  background: #fffbeb;
}
.status-running .status-dot { background: #f59e0b; }
.status-running { color: #d97706; }

.status-pending {
  background: #f5f5f5;
}
.status-pending .status-dot { background: #ccc; }
.status-pending { color: #999; }

/* Time */
.time-text {
  font-size: 0.85rem;
  color: #555;
}

/* Actions */
.actions-cell {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
  align-items: center;
}

.action-btn {
  background: none;
  border: none;
  color: #bbb;
  cursor: pointer;
  padding: 0.25rem;
  font-size: 1.1rem;
  transition: color 0.2s;
  text-decoration: none;
  display: inline-flex;
  align-items: center;
}

.action-btn:hover {
  color: #555;
}

.action-cancel {
  color: #f59e0b;
}

.action-cancel:hover {
  color: #d97706;
}

.action-error {
  color: #f87171;
}

.action-error:hover {
  color: #dc2626;
}

/* Loading / Empty */
.loading-cell,
.empty-cell {
  text-align: center;
  padding: 3rem 1rem !important;
  color: #999;
  font-size: 0.9rem;
}

/* Pagination */
.table-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1rem;
  border-top: 1px solid #f0f0f0;
}

.pagination-info {
  font-size: 0.8rem;
  color: #888;
}

.pagination-buttons {
  display: flex;
  align-items: center;
  gap: 0.25rem;
}

.page-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: none;
  background: none;
  border-radius: 6px;
  font-size: 0.8rem;
  font-weight: 500;
  color: #555;
  cursor: pointer;
  transition: all 0.2s;
}

.page-btn:hover:not(:disabled):not(.active) {
  background: #f5f5f5;
}

.page-btn.active {
  background: #1a1a1a;
  color: #fff;
}

.page-btn:disabled {
  color: #ccc;
  cursor: default;
}

.page-btn .pi {
  font-size: 0.7rem;
}

/* Error dialog */
.error-dialog-text {
  white-space: pre-wrap;
  word-break: break-word;
  margin: 0;
}
</style>
