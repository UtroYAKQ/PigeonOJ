<script setup lang="ts">
/**
 * 账户与安全设置行（并入账户设置页，紧凑行式）：修改密码 / 换绑邮箱（验证码）/ 注销账号，
 * 具体操作均在弹窗内完成；注销为软注销，成功即跳登录页。
 */
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import * as authApi from '@/api/auth'
import * as usersApi from '@/api/users'
import PasswordField from '@/components/auth/PasswordField.vue'
import EmailCodeInput from '@/components/common/EmailCodeInput.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'

const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const pwdForm = reactive({ old_password: '', new_password: '', confirm: '' })
const pwdLoading = ref(false)
const pwdOpen = ref(false)

const emailForm = reactive({ new_email: '', code: '' })
const emailLoading = ref(false)
const emailOpen = ref(false)

const deactivateOpen = ref(false)
const deactivatePassword = ref('')
const deactivating = ref(false)

function openPwd(): void {
  Object.assign(pwdForm, { old_password: '', new_password: '', confirm: '' })
  pwdOpen.value = true
}

function openEmail(): void {
  Object.assign(emailForm, { new_email: '', code: '' })
  emailOpen.value = true
}

async function onChangePassword(): Promise<void> {
  if (!pwdForm.old_password || !pwdForm.new_password) {
    message.warning(t('security.fillPasswords'))
    return
  }
  if (pwdForm.new_password.length < 6) {
    message.warning(t('security.newPasswordShort'))
    return
  }
  if (pwdForm.new_password !== pwdForm.confirm) {
    message.warning(t('security.newPasswordMismatch'))
    return
  }
  pwdLoading.value = true
  try {
    await authApi.changePassword(pwdForm.old_password, pwdForm.new_password)
    message.success(t('security.passwordChanged'))
    Object.assign(pwdForm, { old_password: '', new_password: '', confirm: '' })
    pwdOpen.value = false
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('security.passwordChangeFailed'))
  } finally {
    pwdLoading.value = false
  }
}

async function onChangeEmail(): Promise<void> {
  if (!emailForm.new_email || !emailForm.code) {
    message.warning(t('security.enterEmailCode'))
    return
  }
  emailLoading.value = true
  try {
    await authApi.changeEmail(emailForm.new_email, emailForm.code)
    message.success(t('security.emailChanged'))
    Object.assign(emailForm, { new_email: '', code: '' })
    emailOpen.value = false
    try {
      userStore.$patch({ user: await usersApi.getMe() })
    } catch {
      /* 刷新失败不阻断换绑结果提示 */
    }
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('security.emailChangeFailed'))
  } finally {
    emailLoading.value = false
  }
}

function openDeactivate(): void {
  deactivatePassword.value = ''
  deactivateOpen.value = true
}

async function confirmDeactivate(): Promise<void> {
  if (!deactivatePassword.value) {
    message.warning(t('auth.password'))
    return
  }
  deactivating.value = true
  try {
    await userStore.deactivate(deactivatePassword.value)
    message.success(t('security.deactivated'))
    deactivateOpen.value = false
    void router.push('/login')
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    deactivating.value = false
  }
}
</script>

<template>
  <div class="divide-y divide-border">
    <div class="flex flex-col gap-1.5 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div class="min-w-0">
        <p class="text-[13px] font-medium">{{ t('security.changePassword') }}</p>
        <p class="text-[11.5px] leading-4 text-muted-foreground">{{ t('security.passwordHint') }}</p>
      </div>
      <Button variant="outline" size="sm" class="shrink-0" @click="openPwd">
        {{ t('security.changePassword') }}
      </Button>
    </div>

    <div class="flex flex-col gap-1.5 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div class="min-w-0">
        <p class="text-[13px] font-medium">{{ t('security.changeEmail') }}</p>
        <p class="text-[11.5px] leading-4 text-muted-foreground">{{ t('security.emailHint') }}</p>
      </div>
      <Button variant="outline" size="sm" class="shrink-0" @click="openEmail">
        {{ t('security.changeEmail') }}
      </Button>
    </div>

    <div class="flex flex-col gap-1.5 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div class="min-w-0">
        <p class="text-[13px] font-medium text-destructive">{{ t('security.deactivate') }}</p>
        <p class="text-[11.5px] leading-4 text-muted-foreground">
          {{ t('security.deactivateDescription') }}
        </p>
      </div>
      <Button variant="destructive" size="sm" class="shrink-0" @click="openDeactivate">
        {{ t('security.deactivate') }}
      </Button>
    </div>

    <!-- 修改密码弹窗 -->
    <Dialog v-model:open="pwdOpen">
      <DialogContent class="sm:max-w-[440px]">
        <DialogHeader>
          <DialogTitle class="text-[15px]">{{ t('security.changePassword') }}</DialogTitle>
          <DialogDescription class="text-[12.5px] leading-5">
            {{ t('security.passwordHint') }}
          </DialogDescription>
        </DialogHeader>
        <div class="grid gap-4">
          <div class="grid gap-1.5">
            <Label class="text-[12.5px]">{{ t('security.oldPassword') }}</Label>
            <PasswordField v-model="pwdForm.old_password" autocomplete="current-password" />
          </div>
          <div class="grid gap-1.5">
            <Label class="text-[12.5px]">{{ t('security.newPassword') }}</Label>
            <PasswordField v-model="pwdForm.new_password" autocomplete="new-password" />
          </div>
          <div class="grid gap-1.5">
            <Label class="text-[12.5px]">{{ t('security.confirmNewPassword') }}</Label>
            <PasswordField v-model="pwdForm.confirm" autocomplete="new-password" />
          </div>
        </div>
        <DialogFooter class="gap-2">
          <Button variant="outline" size="sm" :disabled="pwdLoading" @click="pwdOpen = false">
            {{ t('action.cancel') }}
          </Button>
          <Button size="sm" :disabled="pwdLoading" @click="onChangePassword">
            <Loader2 v-if="pwdLoading" class="size-3.5 animate-spin" />
            {{ t('security.changePassword') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 换绑邮箱弹窗 -->
    <Dialog v-model:open="emailOpen">
      <DialogContent class="sm:max-w-[440px]">
        <DialogHeader>
          <DialogTitle class="text-[15px]">{{ t('security.changeEmail') }}</DialogTitle>
          <DialogDescription class="text-[12.5px] leading-5">
            {{ t('security.emailHint') }}
          </DialogDescription>
        </DialogHeader>
        <div class="grid gap-4">
          <div class="grid gap-1.5">
            <Label for="security-new-email" class="text-[12.5px]">
              {{ t('security.newEmail') }}
            </Label>
            <Input
              id="security-new-email"
              v-model="emailForm.new_email"
              type="email"
              autocomplete="email"
              placeholder="you@example.com"
              class="h-9 text-[13px]"
            />
          </div>
          <div class="grid gap-1.5">
            <Label class="text-[12.5px]">{{ t('auth.code') }}</Label>
            <EmailCodeInput
              v-model:code="emailForm.code"
              :email="emailForm.new_email"
              action="change_email"
              @enter="onChangeEmail"
            />
          </div>
        </div>
        <DialogFooter class="gap-2">
          <Button variant="outline" size="sm" :disabled="emailLoading" @click="emailOpen = false">
            {{ t('action.cancel') }}
          </Button>
          <Button size="sm" :disabled="emailLoading" @click="onChangeEmail">
            <Loader2 v-if="emailLoading" class="size-3.5 animate-spin" />
            {{ t('security.confirmEmailChange') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 注销账号弹窗 -->
    <Dialog v-model:open="deactivateOpen">
      <DialogContent class="sm:max-w-[440px]">
        <DialogHeader>
          <DialogTitle class="text-[15px]">{{ t('security.deactivateTitle') }}</DialogTitle>
          <DialogDescription class="text-[12.5px] leading-5">
            {{ t('security.deactivatePrompt') }}
          </DialogDescription>
        </DialogHeader>
        <PasswordField v-model="deactivatePassword" autocomplete="current-password" />
        <DialogFooter class="gap-2">
          <Button
            variant="outline"
            size="sm"
            :disabled="deactivating"
            @click="deactivateOpen = false"
          >
            {{ t('action.cancel') }}
          </Button>
          <Button
            variant="destructive"
            size="sm"
            :disabled="deactivating"
            @click="confirmDeactivate"
          >
            <Loader2 v-if="deactivating" class="size-3.5 animate-spin" />
            {{ t('security.deactivateConfirm') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>