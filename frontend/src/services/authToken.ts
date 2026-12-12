import type { ApiErrorEnvelope } from '@/types/ledgerlens'

export const AUTH_TOKEN_STORAGE_KEY = 'ledgerlens_auth_token'

const DEFAULT_BASE_URL = 'http://localhost:8000/api/v1'
const LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '[::1]'])

export interface AuthLoginPayload {
  username: string
  password: string
  organization_name?: string
  role?: 'seller' | 'admin' | 'member'
}

export interface AuthTokenResponse {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  user_id: string
  organization_id: string
  username: string
  organization_name: string
  role: 'member' | 'admin'
}

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined
  const raw = (configured && configured.trim() ? configured : DEFAULT_BASE_URL).replace(
    /\/+$/,
    '',
  )

  if (typeof window === 'undefined') {
    return raw
  }

  const pageHost = window.location.hostname
  if (!pageHost || LOOPBACK_HOSTS.has(pageHost.toLowerCase())) {
    return raw
  }

  try {
    const parsed = new URL(raw)
    if (LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())) {
      return parsed.pathname.replace(/\/+$/, '') || '/api/v1'
    }
  } catch {
    // Keep relative or non-standard URLs untouched
  }

  return raw
}

export function getStoredAuthToken(): string | null {
  if (typeof window === 'undefined') return null
  try {
    const token =
      sessionStorage.getItem(AUTH_TOKEN_STORAGE_KEY) ??
      localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)
    return token && token.trim() ? token.trim() : null
  } catch {
    return null
  }
}

export function storeAuthToken(token: string): void {
  if (typeof window === 'undefined') return
  try {
    sessionStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token.trim())
    localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY)
  } catch {
    // ignore storage errors
  }
}

export function clearAuthToken(): void {
  if (typeof window === 'undefined') return
  try {
    sessionStorage.removeItem(AUTH_TOKEN_STORAGE_KEY)
    localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY)
  } catch {
    // ignore storage errors
  }
}

export function isJwtExpired(token: string): boolean {
  const parts = token.trim().split('.')
  if (parts.length !== 3) return true
  try {
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = base64 + '='.repeat((-base64.length % 4 + 4) % 4)
    const json = atob(padded)
    const claims = JSON.parse(json) as { exp?: unknown }
    if (typeof claims.exp === 'number') {
      return claims.exp <= Math.floor(Date.now() / 1000)
    }
    return false
  } catch {
    return true
  }
}

export function hasValidStoredAuthToken(): boolean {
  const token = getStoredAuthToken()
  return token !== null && !isJwtExpired(token)
}

export async function loginWorkspaceAuth(
  payload: AuthLoginPayload,
): Promise<AuthTokenResponse> {
  const res = await fetch(`${getApiBaseUrl()}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!res.ok) {
    let message = `Authentication failed (${res.status})`
    try {
      const errBody = (await res.json()) as Partial<ApiErrorEnvelope>
      if (errBody?.error?.message) {
        message = `${errBody.error.code}: ${errBody.error.message}`
      }
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(message)
  }

  const data = (await res.json()) as AuthTokenResponse
  if (!data?.access_token) {
    throw new Error('Authentication server did not return an access token.')
  }
  storeAuthToken(data.access_token)
  return data
}
