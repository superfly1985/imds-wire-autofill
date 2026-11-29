import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '@/api/http'

export interface UserInfo {
  id: number
  username: string
  display_name: string
  email: string
  employee_number: string
  is_admin: boolean
}

export const useAuthStore = defineStore('auth', () => {
  const user = ref<UserInfo | null>(null)
  const loaded = ref(false)

  async function fetchMe(): Promise<void> {
    try {
      const data = await api<{ user: UserInfo | null }>('/api/auth/me')
      user.value = data.user
    } catch {
      user.value = null
    } finally {
      loaded.value = true
    }
  }

  async function loginPassword(account: string, password: string): Promise<UserInfo> {
    const data = await api<{ user: UserInfo }>('/api/auth/login', {
      method: 'POST',
      json: { account, password },
    })
    user.value = data.user
    loaded.value = true
    return data.user
  }

  async function register(payload: {
    employee_number: string
    name: string
    password: string
    email?: string
    username?: string
  }): Promise<UserInfo> {
    const data = await api<{ user: UserInfo }>('/api/auth/register', {
      method: 'POST',
      json: payload,
    })
    user.value = data.user
    loaded.value = true
    return data.user
  }

  async function logout(): Promise<void> {
    await api('/api/auth/logout', { method: 'POST' })
    user.value = null
  }

  return { user, loaded, fetchMe, loginPassword, register, logout }
})
