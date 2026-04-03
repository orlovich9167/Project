import { ref, onMounted, onUnmounted } from 'vue'
import { getProcesses, createProgressStream, cancelProcess } from '../api/client'
import type { TaskInfo } from '../api/client'

const PAGE_SIZE = 10

export function useDashboard() {
  const tasks = ref<TaskInfo[]>([])
  const totalRecords = ref(0)
  const loading = ref(false)
  const page = ref(0)
  const eventSources = new Map<number, EventSource>()

  async function refresh() {
    loading.value = true
    try {
      const { data } = await getProcesses(PAGE_SIZE, page.value * PAGE_SIZE)
      tasks.value = data.items
      totalRecords.value = data.total
      subscribeToRunning()
    } finally {
      loading.value = false
    }
  }

  function onPage(event: { first: number; rows: number }) {
    page.value = Math.floor(event.first / event.rows)
    refresh()
  }

  function subscribeToRunning() {
    for (const [tid, es] of eventSources) {
      const task = tasks.value.find(t => t.task_id === tid)
      if (!task || (task.status !== 'running' && task.status !== 'pending')) {
        es.close()
        eventSources.delete(tid)
      }
    }

    for (const task of tasks.value) {
      if ((task.status === 'running' || task.status === 'pending') && !eventSources.has(task.task_id)) {
        const es = createProgressStream(task.task_id)
        es.onmessage = (event) => {
          const data = JSON.parse(event.data)
          const t = tasks.value.find(x => x.task_id === task.task_id)
          if (!t) return
          if (data.event === 'trace_url') {
            t.langfuse_trace_url = data.url
          } else if (data.event === 'progress') {
            t.progress = data.percent
            if (t.status === 'pending') t.status = 'running'
          } else if (data.event === 'done') {
            t.status = 'completed'
            t.progress = 100
            es.close()
            eventSources.delete(task.task_id)
            refresh()
          } else if (data.event === 'cancelled') {
            t.status = 'cancelled'
            es.close()
            eventSources.delete(task.task_id)
          } else if (data.event === 'error') {
            t.status = 'error'
            t.error = data.message
            es.close()
            eventSources.delete(task.task_id)
          }
        }
        eventSources.set(task.task_id, es)
      }
    }
  }

  async function cancelTask(taskId: number) {
    await cancelProcess(taskId)
  }

  function cleanup() {
    for (const es of eventSources.values()) es.close()
    eventSources.clear()
  }

  onMounted(refresh)
  onUnmounted(cleanup)

  return { tasks, totalRecords, loading, refresh, onPage, cancelTask, pageSize: PAGE_SIZE }
}