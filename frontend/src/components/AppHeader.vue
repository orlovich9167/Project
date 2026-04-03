<template>
  <header class="app-header">
    <div class="header-content">
      <!-- Left: Logo + Nav -->
      <div class="header-left">
        <router-link to="/" class="header-logo">
          <img src="../assets/logo-icon.png" alt="" class="logo-icon" />
          <img src="../assets/logo-text.png" class="logo-text" />
        </router-link>
        <nav class="header-nav">
          <router-link to="/" class="nav-link" :class="{ active: $route.path === '/' }">
            Процессы
          </router-link>
        </nav>
      </div>

      <!-- Right: Search + Actions + Avatar -->
      <div class="header-right">
        <div class="header-search">
          <i class="pi pi-search search-icon"></i>
          <input
            v-model="searchQuery"
            type="text"
            placeholder="Поиск требования..."
            class="search-input"
            @input="$emit('search', searchQuery)"
          />
        </div>
        <button class="header-icon-btn" title="Уведомления">
          <i class="pi pi-bell"></i>
        </button>
        <button class="header-icon-btn" title="Настройки">
          <i class="pi pi-cog"></i>
        </button>
        <div class="header-avatar">
          <div class="avatar-circle">
            <i class="pi pi-user"></i>
          </div>
        </div>
      </div>
    </div>
  </header>
</template>

<script setup lang="ts">
import { ref } from 'vue'

defineEmits<{ search: [query: string] }>()

const searchQuery = ref('')
</script>

<style scoped>
.app-header {
  background: #fff;
  padding: 0 2rem;
  height: 64px;
  display: flex;
  align-items: center;
  border-bottom: 1px solid #eee;
}

.header-content {
  display: flex;
  align-items: center;
  justify-content: space-between;
  max-width: 1200px;
  margin: 0 auto;
  width: 100%;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 2.5rem;
}

.header-logo {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  text-decoration: none;
}

.logo-icon {
  height: 32px;
  width: auto;
}

.logo-text {
  height: 12px;
  width: auto;
}

.header-nav {
  display: flex;
  align-items: center;
}

.nav-link {
  color: #1a1a1a;
  text-decoration: none;
  font-size: 0.9rem;
  font-weight: 500;
  padding-bottom: 2px;
  border-bottom: 1.5px solid transparent;
  transition: border-color 0.2s;
}

.nav-link.active {
  border-bottom-color: #1a1a1a;
}

.nav-link:hover {
  border-bottom-color: #999;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 1rem;
}

.header-search {
  position: relative;
  display: flex;
  align-items: center;
}

.search-icon {
  position: absolute;
  left: 0.75rem;
  color: #999;
  font-size: 0.85rem;
  pointer-events: none;
}

.search-input {
  background: #f5f5f5;
  border: none;
  border-radius: 6px;
  color: #1a1a1a;
  padding: 0.5rem 1rem 0.5rem 2.25rem;
  font-size: 0.85rem;
  width: 240px;
  outline: none;
  transition: background 0.2s, box-shadow 0.2s;
}

.search-input::placeholder {
  color: #999;
}

.search-input:focus {
  background: #efefef;
  box-shadow: 0 0 0 2px rgba(254, 210, 8, 0.3);
}

.header-icon-btn {
  background: none;
  border: none;
  color: #555;
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  border-radius: 50%;
  transition: color 0.2s, background 0.2s;
}

.header-icon-btn:hover {
  color: #1a1a1a;
  background: #f0f0f0;
}

.header-icon-btn .pi {
  font-size: 1.15rem;
}

.header-avatar {
  margin-left: 0.25rem;
}

.avatar-circle {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: linear-gradient(135deg, #fed208, #f0c000);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  border: 2px solid #e6b800;
}

.avatar-circle .pi {
  color: #1a1a1a;
  font-size: 1rem;
}
</style>
