import type { Lang } from '../i18n/translations'

export type { Lang }

export interface CatalogItem {
  id: number
  name: string
  brand: string
  category: string
  style: string
  subcategory?: string
  pricing_mode?: 'per_sqm' | 'per_unit' | string
  description: string
  source_url?: string
  image_url: string
  gallery_images?: string[]
}

export interface CatalogFilters {
  brand?: string
  category?: string
  style?: string
  subcategory?: string
  q?: string
}

export interface Showroom {
  id: number
  city: string
  name: string
  address: string
  phone: string
  whatsapp_number: string
  working_hours: string
  lat: number
  lng: number
}

export interface ShowroomBrief {
  id: number
  city: string
  name: string
  address: string
  phone: string
  working_hours: string
}

export type Temperature = 'hot' | 'warm' | 'cold'

export type PipelineStatus = 'new' | 'contacted' | 'booked' | 'won' | 'lost'

export interface Lead {
  id: number
  session_id: string
  customer_name: string | null
  phone: string | null
  city: string | null
  space_type: string | null
  area_sqm: number | null
  preferred_style: string | null
  estimated_budget: number | null
  nearest_showroom_id: number | null
  nearest_showroom: ShowroomBrief | null
  ai_summary: string | null
  status: string
  temperature: string
  pipeline_status: string
  notes: string | null
  intent_score: number
  budget_tier: string
  labels: string[]
  cities: string[]
  interests: string[]
  channel?: string
  created_at: string
}

export interface LeadStats {
  total: number
  hot: number
  warm: number
  cold: number
  new: number
  contacted: number
  booked: number
  won: number
  lost: number
}

export interface LeadQuery {
  temperature?: string
  status?: string
  city?: string
  q?: string
  sort?: string
}

export interface LeadUpdate {
  status?: PipelineStatus
  notes?: string
}

export interface AdminSession {
  authenticated: boolean
  username: string | null
}

export type ArabicReplyStyle = 'dialect' | 'formal'

export interface AppSettings {
  arabic_reply_style: ArabicReplyStyle
}

export interface AdminNotification {
  id: number
  lead_id: number | null
  severity: string
  title: string
  message: string
  is_read: boolean
  created_at: string
}

export type Card =
  | { type: 'catalog_card'; item: CatalogItem }
  | { type: 'showroom_card'; data: Showroom }

export interface ChatResponse {
  session_id: string
  reply: string
  cards: Card[]
  lead: Lead | null
  session_limit_reached?: boolean
  created_at: string
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  cards: Card[]
  created_at: string
}

export interface ChatHistory {
  session_id: string
  messages: ChatMessage[]
}
