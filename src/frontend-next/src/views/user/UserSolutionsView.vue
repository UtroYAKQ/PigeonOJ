<script setup lang="ts">
import { computed } from 'vue'
import { useUserStore } from '@/stores/user'
import PublicSolutionsPanel from './components/PublicSolutionsPanel.vue'

const userStore = useUserStore()
const userId = computed(() => userStore.user?.id ?? '')
</script>

<template>
  <PublicSolutionsPanel
    v-if="userId"
    :user-id="userId"
    empty-text-key="userProfile.noMySolutions"
    link-base="/user/solutions"
  />
</template>
