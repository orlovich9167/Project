import { ref } from 'vue'
import { uploadRequirements, uploadPassports } from '../api/client'
import type { UploadResult } from '../api/client'

// Singleton state — сохраняется между навигациями
const requirementsFile = ref<UploadResult | null>(null)
const passportFileIds = ref<string[]>([])
const passportNames = ref<string[]>([])
const loading = ref(false)
const error = ref<string | null>(null)

export function useUpload() {

  async function uploadReq(file: File) {
    loading.value = true
    error.value = null
    try {
      const { data } = await uploadRequirements(file)
      requirementsFile.value = data
    } catch (e: any) {
      error.value = e.response?.data?.detail || 'Ошибка загрузки'
    } finally {
      loading.value = false
    }
  }

  async function uploadPass(files: File[]) {
    loading.value = true
    error.value = null
    try {
      const { data } = await uploadPassports(files)
      passportFileIds.value = data.file_ids
      passportNames.value = data.names
    } catch (e: any) {
      error.value = e.response?.data?.detail || 'Ошибка загрузки'
    } finally {
      loading.value = false
    }
  }

  function reset() {
    requirementsFile.value = null
    passportFileIds.value = []
    passportNames.value = []
    error.value = null
  }

  return { requirementsFile, passportFileIds, passportNames, loading, error, uploadReq, uploadPass, reset }
}