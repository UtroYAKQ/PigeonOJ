<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import * as authApi from '@/api/auth'
import AuthLayout from '@/components/auth/AuthLayout.vue'
import PasswordField from '@/components/auth/PasswordField.vue'
import EmailCodeInput from '@/components/common/EmailCodeInput.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { message } from '@/utils/feedback'

const router = useRouter()
const { t } = useI18n()

const form = reactive({ email: '', code: '', password: '', confirm: '' })
const loading = ref(false)

async function onSubmit(): Promise<void> {
  if (!form.email || !form.code || !form.password) {
    message.warning(t('auth.completeReset'))
    return
  }
  if (form.password.length < 6) {
    message.warning(t('auth.passwordTooShort'))
    return
  }
  if (form.password !== form.confirm) {
    message.warning(t('auth.passwordMismatch'))
    return
  }
  loading.value = true
  try {
    await authApi.resetPassword({
      email: form.email,
      code: form.code,
      new_password: form.password,
    })
    message.success(t('auth.resetSuccess'))
    router.push('/login')
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('auth.resetFailed'))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <AuthLayout :title="t('auth.forgotPasswordTitle')">
    <form class="mt-8 grid gap-4" @submit.prevent="onSubmit">
      <div class="grid gap-2">
        <Label for="reset-email" class="text-[13px] font-medium">{{ t('auth.email') }}</Label>
        <Input
          id="reset-email"
          v-model="form.email"
          type="email"
          autocomplete="email"
          placeholder="you@example.com"
          class="h-10 text-[13.5px]"
        />
      </div>

      <div class="grid gap-2">
        <Label class="text-[13px] font-medium">{{ t('auth.code') }}</Label>
        <EmailCodeInput
          v-model:code="form.code"
          :email="form.email"
          action="reset_password"
          @enter="onSubmit"
        />
      </div>

      <div class="grid gap-2">
        <Label for="reset-password" class="text-[13px] font-medium">{{
          t('auth.newPassword')
        }}</Label>
        <PasswordField v-model="form.password" autocomplete="new-password" />
      </div>

      <div class="grid gap-2">
        <Label for="reset-confirm" class="text-[13px] font-medium">{{
          t('auth.confirmNewPassword')
        }}</Label>
        <PasswordField v-model="form.confirm" autocomplete="new-password" />
      </div>

      <Button type="submit" class="mt-1 h-10 w-full" :disabled="loading">
        <Loader2 v-if="loading" class="size-4 animate-spin" />
        <span>{{ t('auth.resetPassword') }}</span>
      </Button>
    </form>

    <p class="mt-6 text-[13px] text-muted-foreground">
      {{ t('auth.rememberedPassword') }}
      <button
        type="button"
        class="font-medium text-foreground underline-offset-4 hover:underline"
        @click="router.push('/login')"
      >
        {{ t('auth.backLogin') }}
      </button>
    </p>
  </AuthLayout>
</template>