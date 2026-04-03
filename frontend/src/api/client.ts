import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

export interface TaskInfo {
  task_id: number
  status: string
  created_at: string
  finished_at: string | null
  duration_seconds: number | null
  progress: number
  requirements_name: string
  requirements_type: string
  passport_names: string[]
  passport_count: number
  langfuse_trace_url: string | null
  report_path: string | null
  error: string | null
}

export interface UploadResult {
  file_id: string
  name: string
  type: string
  size: number
}

export interface PassportsUploadResult {
  file_ids: string[]
  names: string[]
}

export interface StartResult {
  task_id: number
  log_url: string | null
}

export const uploadRequirements = (file: File) => {
  const form = new FormData()
  form.append('file', file)
  return api.post<UploadResult>('/upload/requirements', form)
}

export const uploadPassports = (files: File[]) => {
  const form = new FormData()
  files.forEach(f => form.append('files', f))
  return api.post<PassportsUploadResult>('/upload/passports', form)
}

export const startProcess = (requirementsFileId: string, passportFileIds: string[]) =>
  api.post<StartResult>('/process', {
    requirements_file_id: requirementsFileId,
    passport_file_ids: passportFileIds,
  })

export interface PaginatedTasks {
  items: TaskInfo[]
  total: number
}

export const getProcesses = (limit = 10, offset = 0) =>
  api.get<PaginatedTasks>('/processes', { params: { limit, offset } })

export const getReportUrl = (taskId: number) => `/api/report/${taskId}`

export const cancelProcess = (taskId: number) =>
  api.post(`/process/${taskId}/cancel`)

export const createProgressStream = (taskId: number): EventSource =>
  new EventSource(`/api/progress/${taskId}`)

export interface DashboardStats {
  total_matches: number
  today_matches: number
  storage_used: number
  storage_total: number
}

export const getDashboardStats = () => api.get<DashboardStats>('/stats')

export interface MatchResult {
  attribute: string
  extracted: string | null
  score: number
  status: 'match' | 'partial' | 'mismatch' | 'not_found'
  level: number
  reasoning: string | null
  page?: number
  quote?: string
}

export interface ReportSupplier {
  name: string
  pdf_file: string
  is_analog: boolean
  total_score: number
  recommendation: string
  match_results: MatchResult[]
}

export interface ReportAttribute {
  name: string
  type: string
  required_value: string
}

export interface ReportData {
  position_name: string
  attributes: ReportAttribute[]
  suppliers: ReportSupplier[]
}

export const fetchReportData = (taskId: number) =>
  api.get<ReportData>(`/report/${taskId}/data`)