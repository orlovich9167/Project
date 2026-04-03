<template>
  <div
    class="drop-zone"
    :class="{ 'drop-zone--active': isDragging }"
    @dragover.prevent="isDragging = true"
    @dragleave="isDragging = false"
    @drop.prevent="onDrop"
    @click="openPicker"
  >
    <input ref="inputRef" type="file" :accept="accept" :multiple="multiple" hidden @change="onInput" />
    <div class="drop-zone__icon-wrap">
      <i class="pi pi-cloud-upload drop-zone__icon"></i>
    </div>
    <p class="drop-zone__title">Перетащите файл</p>
    <p class="drop-zone__hint">или выберите файлы с компьютера</p>
    <div class="drop-zone__badges">
      <span class="drop-zone__badge"><i class="pi pi-globe"></i> МАКС. 25 МБ</span>
      <span class="drop-zone__badge"><i class="pi pi-shield"></i> ШИФРОВАНИЕ</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

defineProps<{ accept: string; label?: string; multiple?: boolean }>()
const emit = defineEmits<{ files: [files: File[]] }>()

const isDragging = ref(false)
const inputRef = ref<HTMLInputElement>()

function openPicker() { inputRef.value?.click() }
function onDrop(e: DragEvent) {
  isDragging.value = false
  const files = Array.from(e.dataTransfer?.files || [])
  if (files.length) emit('files', files)
}
function onInput(e: Event) {
  const files = Array.from((e.target as HTMLInputElement).files || [])
  if (files.length) emit('files', files)
}
</script>

<style scoped>
.drop-zone {
  border: 2px dashed #d5d5d5;
  border-radius: 16px;
  padding: 3rem 2rem;
  text-align: center;
  cursor: pointer;
  transition: border-color 0.2s, background 0.2s;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 280px;
}

.drop-zone:hover,
.drop-zone--active {
  border-color: #fed208;
  background: #fffde7;
}

.drop-zone__icon-wrap {
  width: 56px;
  height: 56px;
  border-radius: 14px;
  background: #fff6cc;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 1.25rem;
}

.drop-zone__icon {
  font-size: 1.5rem;
  color: #c5a300;
}

.drop-zone__title {
  font-size: 1.1rem;
  font-weight: 700;
  margin: 0 0 0.35rem;
  color: #1a1a1a;
}

.drop-zone__hint {
  font-size: 0.9rem;
  color: #999;
  margin: 0 0 1.5rem;
}

.drop-zone__badges {
  display: flex;
  gap: 0.75rem;
}

.drop-zone__badge {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.35rem 0.85rem;
  background: #f5f5f5;
  border-radius: 20px;
  font-size: 0.7rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: #666;
}

.drop-zone__badge i {
  font-size: 0.75rem;
}
</style>
