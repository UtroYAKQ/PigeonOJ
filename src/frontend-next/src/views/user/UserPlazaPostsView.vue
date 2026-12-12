<script setup lang="ts">
import { computed } from 'vue'
import { useUserStore } from '@/stores/user'
import PublicPlazaPanel from './components/PublicPlazaPanel.vue'

const userStore = useUserStore()
const userId = computed(() => userStore.user?.id ?? '')
</script>

<template>
  <PublicPlazaPanel
    v-if="userId"
    :user-id="userId"
    empty-text-key="userProfile.noMyPosts"
    link-base="/user/posts"
  />
</template>
