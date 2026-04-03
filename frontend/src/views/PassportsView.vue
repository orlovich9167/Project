<template>
  <div>
    <StepIndicator :steps="['Требования', 'Паспорта']" :active="1" />

    <div class="upload-layout">
      <div class="upload-info">
        <h1 class="upload-title">Загрузка<br>паспортов.</h1>
        <p class="upload-desc">
          Загрузите PDF-паспорта поставщиков
          для сопоставления с требованиями проекта.
          Система извлечёт ключевые параметры
          и проведёт автоматический анализ.
        </p>
        <ul class="upload-features">
          <li>
            <img src="../assets/check-filled.svg" alt="" class="upload-check" />
            <span>МНОЖЕСТВЕННАЯ ЗАГРУЗКА</span>
          </li>
          <li>
            <img src="../assets/check-filled.svg" alt="" class="upload-check" />
            <span>АВТОМАТИЧЕСКИЙ OCR-ПАРСИНГ</span>
          </li>
        </ul>

        <div class="pass-req-context">
          <span class="pass-req-label">Требования:</span>
          <span class="pass-req-name">{{ reqName }}</span>
        </div>
      </div>

      <div class="upload-card">
        <div v-if="passportNames.length" class="pass-file-list">
          <div v-for="(name, i) in passportNames" :key="i" class="uploaded-file">
            <div class="uploaded-file__icon">
              <i class="pi pi-file-pdf"></i>
            </div>
            <div class="uploaded-file__info">
              <div class="uploaded-file__header">
                <span class="uploaded-file__name">{{ name }}</span>
                <span class="uploaded-file__status">100% ЗАВЕРШЕНО</span>
              </div>
              <div class="uploaded-file__progress">
                <div class="uploaded-file__progress-bar"></div>
              </div>
            </div>
            <button class="uploaded-file__remove" @click="removePassport(i)">
              <i class="pi pi-trash"></i>
            </button>
          </div>
        </div>

        <FileDropZone accept=".pdf" :multiple="true" @files="onFiles" />

        <p v-if="error" class="upload-error">{{ error }}</p>
      </div>
    </div>

    <div class="upload-actions">
      <router-link to="/new/requirements" class="btn-back">
        <i class="pi pi-arrow-left"></i>
        НАЗАД
      </router-link>
      <button
        class="btn-next"
        :disabled="!passportFileIds.length || processLoading"
        @click="launch"
      >
        <template v-if="processLoading">
          <i class="pi pi-spin pi-spinner"></i>
          ОБРАБОТКА...
        </template>
        <template v-else>
          ЗАПУСТИТЬ ОБРАБОТКУ
          <i class="pi pi-arrow-right"></i>
        </template>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import StepIndicator from '../components/StepIndicator.vue'
import FileDropZone from '../components/FileDropZone.vue'
import { useUpload } from '../composables/useUpload'
import { useProcess } from '../composables/useProcess'

const route = useRoute()
const router = useRouter()
const reqId = route.query.reqId as string
const reqName = route.query.reqName as string

const { passportFileIds, passportNames, error, uploadPass } = useUpload()
const { start, loading: processLoading } = useProcess()

async function onFiles(files: File[]) { await uploadPass(files) }

function removePassport(index: number) {
  passportFileIds.value.splice(index, 1)
  passportNames.value.splice(index, 1)
}

async function launch() {
  await start(reqId, passportFileIds.value)
  router.push('/')
}
</script>

<style scoped>
.upload-features {
  margin-bottom: 2rem;
}

.pass-req-context {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.75rem 1rem;
  background: #f9f9f9;
  border-radius: 10px;
  border: 1px solid #eee;
}

.pass-req-label {
  font-size: 0.8rem;
  color: #999;
  font-weight: 600;
}

.pass-req-name {
  font-size: 0.85rem;
  font-weight: 700;
  color: #1a1a1a;
}

.pass-file-list {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  margin-bottom: 1.25rem;
}
</style>
