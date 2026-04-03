<template>
  <div>
    <StepIndicator :steps="['Требования', 'Паспорта']" :active="0" />

    <div class="upload-layout">
      <div class="upload-info">
        <h1 class="upload-title">Загрузка<br>спецификаций.</h1>
        <p class="upload-desc">
          Загрузите требования к проекту в формате
          JSON или PDF. Наш оркестратор
          проанализирует технические параметры
          для подбора поставщиков.
        </p>
        <ul class="upload-features">
          <li>
            <img src="../assets/check-filled.svg" alt="" class="upload-check" />
            <span>СТАНДАРТИЗИРОВАННЫЕ JSON-СХЕМЫ</span>
          </li>
          <li>
            <img src="../assets/check-filled.svg" alt="" class="upload-check" />
            <span>ПРЯМОЙ ПАРСИНГ PDF (OCR)</span>
          </li>
        </ul>
      </div>

      <div class="upload-card">
        <div class="req-tabs">
          <button
            v-for="tab in tabs"
            :key="tab.value"
            class="req-tab"
            :class="{ 'req-tab--active': activeTab === tab.value }"
            @click="activeTab = tab.value"
          >
            {{ tab.label }}
          </button>
        </div>

        <FileDropZone
          v-if="!uploadResult"
          :accept="activeTab === 'json' ? '.json' : '.pdf'"
          @files="onFiles"
        />

        <div v-else class="uploaded-file">
          <div class="uploaded-file__icon">
            <span v-if="uploadResult.type === 'application/json' || uploadResult.name.endsWith('.json')">{ }</span>
            <i v-else class="pi pi-file-pdf"></i>
          </div>
          <div class="uploaded-file__info">
            <div class="uploaded-file__header">
              <span class="uploaded-file__name">{{ uploadResult.name }}</span>
              <span class="uploaded-file__status">100% ЗАВЕРШЕНО</span>
            </div>
            <div class="uploaded-file__progress">
              <div class="uploaded-file__progress-bar"></div>
            </div>
          </div>
          <button class="uploaded-file__remove" @click="uploadResult = null">
            <i class="pi pi-trash"></i>
          </button>
        </div>

        <p v-if="error" class="upload-error">{{ error }}</p>
      </div>
    </div>

    <div class="upload-actions">
      <router-link to="/" class="btn-back">
        <i class="pi pi-arrow-left"></i>
        НАЗАД
      </router-link>
      <button class="btn-next" :disabled="!uploadResult" @click="next">
        ДАЛЕЕ
        <i class="pi pi-arrow-right"></i>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import StepIndicator from '../components/StepIndicator.vue'
import FileDropZone from '../components/FileDropZone.vue'
import { useUpload } from '../composables/useUpload'

const router = useRouter()
const { requirementsFile: uploadResult, error, uploadReq } = useUpload()
const activeTab = ref<'json' | 'pdf'>('json')
const tabs = [
  { value: 'json' as const, label: 'JSON' },
  { value: 'pdf' as const, label: 'PDF' },
]

async function onFiles(files: File[]) { await uploadReq(files[0]) }

function next() {
  if (uploadResult.value) {
    router.push({
      name: 'passports',
      query: { reqId: uploadResult.value.file_id, reqName: uploadResult.value.name, reqType: uploadResult.value.type },
    })
  }
}
</script>

<style scoped>
.req-tabs {
  display: flex;
  justify-content: flex-end;
  gap: 0;
  margin-bottom: 1.25rem;
}

.req-tab {
  padding: 0.55rem 1.4rem;
  border: 1px solid #e0e0e0;
  background: #fff;
  color: #555;
  cursor: pointer;
  font-size: 0.85rem;
  font-weight: 600;
  transition: all 0.2s;
}

.req-tab:first-child {
  border-radius: 8px 0 0 8px;
}

.req-tab:last-child {
  border-radius: 0 8px 8px 0;
}

.req-tab--active {
  background: #f5f5f5;
  color: #1a1a1a;
  font-weight: 700;
}
</style>
