<template>
  <div class="steps-wrapper">
    <div class="steps">
      <div v-for="(step, i) in steps" :key="i" class="step" :class="{ 'step--active': i === active, 'step--done': i < active }">
        <div class="step__icon-wrap">
          <div class="step__icon">
            <i :class="stepIcons[i]"></i>
          </div>
        </div>
        <span class="step__label">{{ step }}</span>
      </div>
      <div class="step__line" :style="lineStyle"></div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ steps: string[]; active: number }>()

const stepIcons = ['pi pi-file', 'pi pi-calendar']

const lineStyle = computed(() => {
  const pct = props.active / (props.steps.length - 1) * 100
  return {
    background: `linear-gradient(to right, #fed208 ${pct}%, #e8e8e8 ${pct}%)`,
  }
})
</script>

<style scoped>
.steps-wrapper {
  display: flex;
  justify-content: center;
  padding: 2.5rem 0 1.5rem;
}

.steps {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  position: relative;
  width: 540px;
}

.step__line {
  position: absolute;
  top: 26px;
  left: 52px;
  right: 52px;
  height: 3px;
  border-radius: 2px;
  z-index: 0;
}

.step {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.6rem;
  position: relative;
  z-index: 1;
}

.step__icon-wrap {
  width: 52px;
  height: 52px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f5f5f5;
  border: 3px solid #e8e8e8;
  transition: all 0.3s;
}

.step--active .step__icon-wrap,
.step--done .step__icon-wrap {
  background: #fff9db;
  border-color: #fed208;
}

.step__icon {
  font-size: 1.2rem;
  color: #bbb;
  transition: color 0.3s;
}

.step--active .step__icon,
.step--done .step__icon {
  color: #705D00;
}

.step__label {
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #aaa;
}

.step--active .step__label,
.step--done .step__label {
  color: #1a1a1a;
}
</style>
