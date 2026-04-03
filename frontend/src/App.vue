<template>
  <AppHeader />
  <main class="page-container">
    <router-view />
  </main>
</template>

<script setup lang="ts">
import AppHeader from './components/AppHeader.vue'
</script>