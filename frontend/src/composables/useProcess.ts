import { ref } from 'vue'
import { startProcess } from '../api/client'

export function useProcess() {
  const taskId = ref<number | null>(null)
  const logUrl = ref<string | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function start(requirementsFileId: string, passportFileIds: string[]) {
    loading.value = true
    error.value = null
    try {
      const { data } = await startProcess(requirementsFileId, passportFileIds)
      taskId.value = data.task_id
      logUrl.value = data.log_url
    } catch (e: any) {
      error.value = e.response?.data?.detail || 'Ошибка запуска'
    } finally {
      loading.value = false
    }
  }

  return { taskId, logUrl, loading, error, start }
}