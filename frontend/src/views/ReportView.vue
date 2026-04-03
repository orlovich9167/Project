<template>
  <div>
    <div v-if="loading" class="loading-state">
      <i class="pi pi-spin pi-spinner" style="font-size: 2rem; color: #999"></i>
    </div>

    <div v-else-if="error" class="error-state">
      <p>{{ error }}</p>
      <router-link to="/" class="btn-new">&#8592; &#1053;&#1072;&#1079;&#1072;&#1076; &#1082; &#1087;&#1088;&#1086;&#1094;&#1077;&#1089;&#1089;&#1072;&#1084;</router-link>
    </div>

    <div v-else-if="report" class="page-content">
      <div class="page-header">
        <div class="page-header-text">
          <span class="page-subtitle">РЕЗУЛЬТАТ СОПОСТАВЛЕНИЯ</span>
          <h1 class="page-title">{{ report.position_name }}</h1>
        </div>
        <router-link to="/new/requirements" class="btn-new">
          <i class="pi pi-plus"></i>
          Новый запуск
        </router-link>
      </div>

      <div class="toggle-row">
        <label class="toggle-label">
          Скрыть значения требований
          <input v-model="hideRequirements" type="checkbox" class="toggle-input" />
          <span class="toggle-track"></span>
        </label>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="th-attr">
                Наименование
                <small>Требования</small>
              </th>
              <th v-if="!hideRequirements" class="th-req">
                Значение требований
                <small>Значения</small>
              </th>
              <th
                v-for="supplier in report.suppliers"
                :key="supplier.name"
                class="th-supplier"
              >
                <div class="score-ring-wrap">
                  <svg class="score-ring-svg" viewBox="0 0 40 40">
                    <circle class="score-ring-bg" cx="20" cy="20" r="16" />
                    <circle
                      class="score-ring-fg"
                      cx="20" cy="20" r="16"
                      :stroke="scoreColor(supplier.total_score)"
                      :stroke-dasharray="circumference"
                      :stroke-dashoffset="ringOffset(supplier.total_score)"
                      transform="rotate(-90 20 20)"
                    />
                  </svg>
                  <span class="score-pct" :style="{ color: scoreColor(supplier.total_score) }">
                    {{ Math.round(supplier.total_score) }}%
                  </span>
                </div>
                <div class="supplier-name" :title="supplier.name">{{ supplier.name }}</div>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="attr in report.attributes" :key="attr.name">
              <td class="attr-name">{{ attr.name }}</td>
              <td v-if="!hideRequirements" class="req-val">{{ attr.required_value }}</td>
              <td
                v-for="supplier in report.suppliers"
                :key="supplier.name"
                class="supplier-cell"
                :class="[cellBg(matchFor(supplier, attr.name)), { 'cell-clickable': pdfUrl(supplier, matchFor(supplier, attr.name)) }]"
              >
                <div class="cell-content">
                  <span
                    class="status-dot"
                    :class="dotClass(matchFor(supplier, attr.name))"
                  ></span>
                  <a
                    v-if="pdfUrl(supplier, matchFor(supplier, attr.name))"
                    :href="pdfUrl(supplier, matchFor(supplier, attr.name))!"
                    target="_blank"
                    class="extracted-link"
                  >
                    {{ displayExtracted(matchFor(supplier, attr.name)) }}
                  </a>
                  <span
                    v-else
                    :class="{ 'text-muted': matchFor(supplier, attr.name)?.status === 'not_found' }"
                  >
                    {{ displayExtracted(matchFor(supplier, attr.name)) }}
                  </span>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="legend">
        <div class="legend-item"><span class="legend-dot dot-match"></span> Совпадение (&ge;90%)</div>
        <div class="legend-item"><span class="legend-dot dot-partial"></span> Частичное (50-89%)</div>
        <div class="legend-item"><span class="legend-dot dot-mismatch"></span> Несоответствие (&lt;50%)</div>
        <div class="legend-item"><span class="legend-dot dot-notfound"></span> Не найдено</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { fetchReportData, type ReportData, type ReportSupplier, type MatchResult } from '../api/client'

const props = defineProps<{ id: string }>()

const report = ref<ReportData | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const hideRequirements = ref(false)

const circumference = 2 * Math.PI * 16

function scoreColor(score: number): string {
  if (score >= 85) return '#4caf50'
  if (score >= 65) return '#ff9800'
  return '#ef5350'
}

function ringOffset(score: number): number {
  return circumference * (1 - score / 100)
}

function matchFor(supplier: ReportSupplier, attrName: string): MatchResult | undefined {
  return supplier.match_results.find(m => m.attribute === attrName)
}

function cellBg(match: MatchResult | undefined): string {
  if (!match || match.status === 'not_found') return 'bg-notfound'
  if (match.status === 'match') return 'bg-match'
  if (match.status === 'partial') return 'bg-partial'
  return 'bg-mismatch'
}

function dotClass(match: MatchResult | undefined): string {
  if (!match || match.status === 'not_found') return 'dot-notfound'
  if (match.status === 'match') return 'dot-match'
  if (match.status === 'partial') return 'dot-partial'
  return 'dot-mismatch'
}

function displayExtracted(match: MatchResult | undefined): string {
  if (!match || match.status === 'not_found' || match.extracted == null) return '\u2014'
  return match.extracted
}

function pdfUrl(supplier: ReportSupplier, match: MatchResult | undefined): string | null {
  if (!match?.page) return null
  return `/api/report/${props.id}/pdf/${supplier.pdf_file}#page=${match.page}`
}

onMounted(async () => {
  try {
    const { data } = await fetchReportData(Number(props.id))
    report.value = data
  } catch {
    error.value = '\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0437\u0430\u0433\u0440\u0443\u0437\u0438\u0442\u044c \u043e\u0442\u0447\u0451\u0442'
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.loading-state, .error-state {
  display: flex; flex-direction: column; align-items: center;
  justify-content: center; min-height: 60vh; gap: 1rem; color: #666;
}

.page-content { max-width: 1200px; margin: 0 auto; }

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

.toggle-row { display: flex; justify-content: flex-end; margin-bottom: 12px; }
.toggle-label {
  display: flex; align-items: center; gap: 8px;
  font-size: 13px; color: #666; cursor: pointer;
}
.toggle-input { display: none; }
.toggle-track {
  width: 38px; height: 22px; background: #ccc; border-radius: 11px;
  position: relative; transition: background 0.2s;
}
.toggle-track::after {
  content: ''; position: absolute; top: 3px; left: 3px;
  width: 16px; height: 16px; background: #fff; border-radius: 50%;
  transition: left 0.2s; box-shadow: 0 1px 2px rgba(0,0,0,0.15);
}
.toggle-input:checked + .toggle-track { background: #fed208; }
.toggle-input:checked + .toggle-track::after { left: 19px; }

.table-wrap {
  background: #fff; border-radius: 12px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  overflow: auto; max-height: 75vh;
}
table { width: 100%; border-collapse: collapse; font-size: 13px; }

thead th {
  padding: 14px 16px; text-align: left; font-weight: 600;
  background: #fafafa; border-bottom: 1px solid #eee; vertical-align: bottom;
  position: sticky; top: 0; z-index: 2;
}
.th-attr { width: 160px; }
.th-attr small, .th-req small {
  display: block; font-size: 11px; color: #999;
  font-weight: 400; text-transform: uppercase; letter-spacing: 0.3px;
}
.th-req { width: 180px; }
.th-supplier {
  text-align: center; min-width: 240px; padding: 16px 12px 12px;
  border-left: 1px solid #f0f0f0;
}

.score-ring-wrap { display: flex; flex-direction: column; align-items: center; margin-bottom: 6px; }
.score-ring-svg { width: 48px; height: 48px; }
.score-ring-bg { fill: none; stroke: #eee; stroke-width: 4; }
.score-ring-fg { fill: none; stroke-width: 4; stroke-linecap: round; }
.score-pct { font-size: 13px; font-weight: 700; margin-top: 4px; }
.supplier-name {
  font-size: 12px; color: #555; max-width: 220px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  text-align: center; margin: 0 auto;
}

tbody tr:nth-child(even) td.attr-name,
tbody tr:nth-child(even) td.req-val { background: #fafafa; }
tbody td {
  padding: 12px 16px; border-bottom: 1px solid #f0f0f0;
  vertical-align: top; line-height: 1.5;
}
.attr-name { font-weight: 500; color: #333; }
.req-val { color: #555; }
.supplier-cell { border-left: 1px solid #f0f0f0; }

.cell-content { display: flex; align-items: flex-start; gap: 8px; }
.status-dot {
  width: 8px; height: 8px; border-radius: 50%;
  margin-top: 5px; flex-shrink: 0;
}
.dot-match { background: #4caf50; }
.dot-partial { background: #ffc107; }
.dot-mismatch { background: #ef5350; }
.dot-notfound { background: #ccc; }

.bg-match { background: #edf7ed; }
.bg-partial { background: #fff9e0; }
.bg-mismatch { background: #ffecec; }
.bg-notfound { background: #f5f5f5; }

.text-muted { color: #999; }

.extracted-link {
  color: inherit;
  text-decoration: none;
  cursor: pointer;
}

.cell-clickable {
  transition: filter 0.15s ease;
}

.cell-clickable:hover {
  filter: brightness(0.92);
}

.legend { display: flex; gap: 24px; padding: 16px 0; font-size: 12px; color: #888; }
.legend-item { display: flex; align-items: center; gap: 6px; }
.legend-dot { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
</style>
