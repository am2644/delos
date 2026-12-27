import type {
  AdminNotification,
  AdminSession,
  AppSettings,
  CatalogItem,
  ChatHistory,
  ChatResponse,
  Lang,
  Lead,
  LeadQuery,
  LeadStats,
  LeadUpdate,
  Showroom,
} from './types'
import { APP_BASE_PATH } from './url'

function defaultApiBase(): string {
  if (typeof window === 'undefined') return 'http://localhost:8000'
  // Vite dev server runs on 5173 while FastAPI runs on 8000; keep the hostname so
  // the admin session cookie stays same-site. In production the SPA is served by
  // FastAPI itself (optionally under VITE_BASE_PATH, e.g. /delos), so use the
  // same origin plus the configured base path.
  if (window.location.port === '5173') {
    return `${window.location.protocol}//${window.location.hostname}:8000`
  }
  return APP_BASE_PATH
}

const API_BASE = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? defaultApiBase()
).replace(/\/$/, '')

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function leadQueryString(filters?: LeadQuery): string {
  const params = new URLSearchParams()
  if (filters?.temperature && filters.temperature !== 'all') {
    params.set('temperature', filters.temperature)
  }
  if (filters?.status && filters.status !== 'all') params.set('status', filters.status)
  if (filters?.city && filters.city !== 'all') params.set('city', filters.city)
  if (filters?.q && filters.q.trim()) params.set('q', filters.q.trim())
  if (filters?.sort) params.set('sort', filters.sort)
  const qs = params.toString()
  return qs ? `?${qs}` : ''
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown }
    if (typeof data?.detail === 'string' && data.detail.trim()) return data.detail
  } catch {
    // Fall through to the generic status message.
  }
  return `API request failed: ${response.status}`
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options?.headers ?? {}),
    },
  })
  if (!response.ok) {
    throw new ApiError(await errorMessage(response), response.status)
  }
  return (await response.json()) as T
}

function audioFileExtension(mime: string): string {
  const type = mime.toLowerCase()
  if (type.includes('ogg')) return 'ogg'
  if (type.includes('m4a') || type.includes('mp4')) return 'm4a'
  if (type.includes('wav')) return 'wav'
  if (type.includes('mpeg') || type.includes('mp3')) return 'mp3'
  return 'webm'
}

export const api = {
  chat: (payload: { session_id: string; message: string; language: Lang }) =>
    request<ChatResponse>('/api/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  history: (sessionId: string) =>
    request<ChatHistory>(`/api/chat/${encodeURIComponent(sessionId)}`),

  transcribe: async (audio: Blob): Promise<{ text: string }> => {
    const form = new FormData()
    form.append('file', audio, `voice.${audioFileExtension(audio.type)}`)
    const response = await fetch(`${API_BASE}/api/voice/transcribe`, {
      method: 'POST',
      credentials: 'include',
      body: form,
    })
    if (!response.ok) {
      throw new ApiError(await errorMessage(response), response.status)
    }
    return (await response.json()) as { text: string }
  },

  catalog: (filters?: { style?: string; category?: string }) => {
    const params = new URLSearchParams()
    if (filters?.style) params.set('style', filters.style)
    if (filters?.category) params.set('category', filters.category)
    const qs = params.toString()
    return request<CatalogItem[]>(`/api/catalog${qs ? `?${qs}` : ''}`)
  },

  showrooms: () => request<Showroom[]>('/api/showrooms'),

  // ---- Admin auth ----
  adminLogin: (username: string, password: string) =>
    request<AdminSession>('/api/admin/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),

  adminLogout: () => request<AdminSession>('/api/admin/logout', { method: 'POST' }),

  adminMe: () => request<AdminSession>('/api/admin/me'),

  // ---- Admin settings ----
  getSettings: () => request<AppSettings>('/api/admin/settings'),

  updateSettings: (payload: AppSettings) =>
    request<AppSettings>('/api/admin/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  // ---- Admin CRM ----
  leads: (filters?: LeadQuery) =>
    request<Lead[]>(`/api/leads${leadQueryString(filters)}`),

  leadStats: () => request<LeadStats>('/api/leads/stats'),

  updateLead: (id: number, payload: LeadUpdate) =>
    request<Lead>(`/api/leads/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  exportLeads: async (filters?: LeadQuery): Promise<Blob> => {
    const response = await fetch(
      `${API_BASE}/api/leads/export${leadQueryString(filters)}`,
      { credentials: 'include' },
    )
    if (!response.ok) {
      throw new ApiError(await errorMessage(response), response.status)
    }
    return await response.blob()
  },

  notifications: () => request<AdminNotification[]>('/api/notifications'),

  markNotificationRead: (id: number) =>
    request<AdminNotification>(`/api/notifications/${id}/read`, {
      method: 'POST',
    }),
}
