import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  Download,
  Flame,
  LoaderCircle,
  LogOut,
  MessageCircle,
  Phone,
  RefreshCw,
  RotateCcw,
  Search,
  Snowflake,
  Sparkles,
  Thermometer,
  Users,
} from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import { ApiError, api } from '../lib/api'
import { formatArea, formatDateTime } from '../lib/format'
import { cityLabel, interestLabel, pipelineStatusLabel, spaceLabel, styleLabel } from '../lib/labels'
import { assetUrl } from '../lib/url'
import type {
  ArabicReplyStyle,
  Lead,
  LeadQuery,
  LeadStats,
  PipelineStatus,
  Temperature,
} from '../lib/types'
import LeadDrawer from './LeadDrawer'
import TemperatureBadge from './TemperatureBadge'

interface CrmViewProps {
  username: string | null
  onLogout: () => void | Promise<void>
  onSessionExpired: () => void
}

type TempFilter = 'all' | Temperature
type StatusFilter = 'all' | PipelineStatus
type CityFilter = 'all' | 'Baghdad' | 'Erbil' | 'Sulaymaniyah' | 'Kirkuk'
type SortOption = 'newest' | 'score_desc' | 'oldest'

interface Filters {
  temperature: TempFilter
  status: StatusFilter
  city: CityFilter
  sort: SortOption
  q: string
}

const DEFAULT_FILTERS: Filters = {
  temperature: 'all',
  status: 'all',
  city: 'all',
  sort: 'newest',
  q: '',
}

const CARD_SHADOW =
  'shadow-[0_1px_2px_rgba(44,34,32,0.04),0_14px_34px_-20px_rgba(44,34,32,0.28)]'

const SELECT_CLASS =
  'h-10 cursor-pointer rounded-xl border border-delos-dark/10 bg-delos-cream px-3 text-[11px] font-medium text-delos-text outline-none transition-all duration-300 hover:border-delos-gold/50 focus:border-delos-gold focus:ring-4 focus:ring-delos-gold/15'

const HEADER_BUTTON =
  'inline-flex h-10 items-center gap-2 rounded-full border border-delos-gold/35 bg-delos-cream/[0.04] px-4 text-[10px] font-semibold uppercase tracking-[0.16em] text-delos-cream transition-all duration-300 hover:border-delos-gold hover:bg-delos-gold hover:text-delos-dark disabled:opacity-60'

function whatsappNumber(phone: string): string {
  const digits = phone.replace(/\D/g, '')
  if (!digits) return ''
  if (digits.startsWith('964')) return digits
  if (digits.startsWith('0')) return `964${digits.slice(1)}`
  return `964${digits}`
}

function initials(name: string | null): string {
  const parts = (name ?? '').trim().split(/\s+/).filter(Boolean)
  if (!parts.length) return 'V'
  return parts
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('')
}

function LeadAvatar({ name }: { name: string | null }) {
  return (
    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-delos-gold/30 bg-delos-gold/10 font-serif text-[13px] font-medium text-delos-dark">
      {initials(name)}
    </span>
  )
}

function KpiCard({
  label,
  value,
  icon,
  active,
  tone,
  onClick,
}: {
  label: string
  value: number
  icon: ReactNode
  active: boolean
  tone: 'gold' | 'copper' | 'muted'
  onClick: () => void
}) {
  const iconTone =
    tone === 'copper'
      ? active
        ? 'bg-delos-copper text-delos-cream'
        : 'bg-delos-copper/10 text-delos-copper'
      : active
        ? 'bg-delos-gold text-delos-dark'
        : 'bg-delos-cream text-delos-gold'

  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`group rounded-2xl border p-5 text-start transition-all duration-300 ${
        active
          ? 'border-delos-gold bg-delos-gold/10 ring-1 ring-delos-gold/40 shadow-[0_14px_34px_-18px_rgba(196,154,122,0.65)]'
          : `border-delos-dark/[0.07] bg-delos-ivory/55 hover:-translate-y-0.5 hover:border-delos-gold/40 hover:bg-delos-cream ${CARD_SHADOW}`
      }`}
    >
      <div className="flex items-center justify-between gap-3">
        <span className="text-[9.5px] font-semibold uppercase tracking-[0.2em] text-delos-muted">
          {label}
        </span>
        <span
          className={`flex h-9 w-9 items-center justify-center rounded-xl transition-colors duration-300 ${iconTone}`}
        >
          {icon}
        </span>
      </div>
      <span className="mt-3.5 block font-serif text-[2.1rem] font-light leading-none text-delos-dark">
        {value}
      </span>
    </button>
  )
}

function PipelineSelect({
  lead,
  disabled,
  onChange,
}: {
  lead: Lead
  disabled: boolean
  onChange: (next: PipelineStatus) => void
}) {
  const { t } = useI18n()
  const value = lead.pipeline_status || 'new'
  const options: PipelineStatus[] = ['new', 'contacted', 'booked', 'won', 'lost']
  return (
    <select
      value={value}
      disabled={disabled}
      aria-label={`Status for ${lead.customer_name ?? 'lead'}`}
      onClick={(event) => event.stopPropagation()}
      onChange={(event) => {
        event.stopPropagation()
        onChange(event.target.value as PipelineStatus)
      }}
      className="h-8 cursor-pointer rounded-full border border-delos-dark/10 bg-delos-cream px-3 text-[10px] font-semibold uppercase tracking-[0.1em] text-delos-dark outline-none transition-all duration-300 hover:border-delos-gold/60 focus:border-delos-gold focus:ring-4 focus:ring-delos-gold/15 disabled:cursor-wait disabled:opacity-50"
    >
      {options.map((option) => (
        <option key={option} value={option}>
          {pipelineStatusLabel(t, option)}
        </option>
      ))}
    </select>
  )
}

function PhoneActions({ lead }: { lead: Lead }) {
  const { t } = useI18n()
  if (!lead.phone) return <span className="text-delos-muted">—</span>
  const wa = whatsappNumber(lead.phone)
  return (
    <div className="flex flex-col gap-1.5">
      <a
        href={`tel:${lead.phone}`}
        onClick={(event) => event.stopPropagation()}
        className="inline-flex items-center gap-1.5 text-[12px] font-medium text-delos-text transition-colors duration-300 hover:text-delos-gold"
        dir="ltr"
      >
        <Phone className="h-3 w-3" />
        {lead.phone}
      </a>
      {wa && (
        <a
          href={`https://wa.me/${wa}?text=${encodeURIComponent(t('waPrefill'))}`}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(event) => event.stopPropagation()}
          className="inline-flex w-fit items-center gap-1.5 rounded-full border border-delos-dark/10 bg-delos-ivory/70 px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.12em] text-delos-muted transition-colors duration-300 hover:border-delos-gold/50 hover:text-delos-dark"
        >
          <MessageCircle className="h-2.5 w-2.5" />
          {t('crmWhatsApp')}
        </a>
      )}
    </div>
  )
}

function CityChips({ lead }: { lead: Lead }) {
  const { t } = useI18n()
  const cities = lead.cities && lead.cities.length > 0 ? lead.cities : lead.city ? [lead.city] : []
  if (cities.length === 0) return <span className="text-delos-muted">—</span>
  return (
    <div className="flex flex-wrap gap-1">
      {cities.map((city) => (
        <span
          key={city}
          className="whitespace-nowrap rounded-full border border-delos-gold/35 bg-delos-gold/5 px-2 py-px text-[9px] font-medium uppercase tracking-[0.06em] text-delos-muted"
        >
          {cityLabel(t, city)}
        </span>
      ))}
    </div>
  )
}

function InterestChips({ lead }: { lead: Lead }) {
  const interests = lead.interests ?? []
  if (interests.length === 0) return null
  return (
    <div className="flex flex-wrap gap-1">
      {interests.map((interest) => (
        <span
          key={interest}
          className="whitespace-nowrap rounded-full border border-delos-dark/10 bg-delos-ivory/70 px-2 py-px text-[8.5px] font-medium uppercase tracking-[0.06em] text-delos-muted"
        >
          {interestLabel(interest)}
        </span>
      ))}
    </div>
  )
}

export default function CrmView({ username, onLogout, onSessionExpired }: CrmViewProps) {
  const { t, lang } = useI18n()
  const [leads, setLeads] = useState<Lead[] | null>(null)
  const [stats, setStats] = useState<LeadStats | null>(null)
  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS)
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [spinning, setSpinning] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [updatingId, setUpdatingId] = useState<number | null>(null)
  const [arabicStyle, setArabicStyle] = useState<ArabicReplyStyle | null>(null)
  const [savingStyle, setSavingStyle] = useState(false)
  const [styleError, setStyleError] = useState(false)
  const requestSeq = useRef(0)

  useEffect(() => {
    let cancelled = false
    api
      .getSettings()
      .then((settings) => {
        if (!cancelled) setArabicStyle(settings.arabic_reply_style)
      })
      .catch((error) => {
        if (error instanceof ApiError && error.status === 401) onSessionExpired()
      })
    return () => {
      cancelled = true
    }
  }, [onSessionExpired])

  const changeArabicStyle = async (next: ArabicReplyStyle) => {
    if (savingStyle || next === arabicStyle) return
    setSavingStyle(true)
    setStyleError(false)
    try {
      const updated = await api.updateSettings({ arabic_reply_style: next })
      setArabicStyle(updated.arabic_reply_style)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        onSessionExpired()
        return
      }
      setStyleError(true)
    } finally {
      setSavingStyle(false)
    }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(filters.q), 300)
    return () => window.clearTimeout(timer)
  }, [filters.q])

  const query: LeadQuery = useMemo(
    () => ({
      temperature: filters.temperature,
      status: filters.status,
      city: filters.city,
      sort: filters.sort,
      q: debouncedQuery,
    }),
    [filters.temperature, filters.status, filters.city, filters.sort, debouncedQuery],
  )

  const load = useCallback(async () => {
    const seq = ++requestSeq.current
    try {
      const [leadRows, statsData] = await Promise.all([api.leads(query), api.leadStats()])
      if (seq !== requestSeq.current) return
      setLeads(leadRows)
      setStats(statsData)
    } catch (error) {
      if (seq !== requestSeq.current) return
      if (error instanceof ApiError && error.status === 401) {
        onSessionExpired()
      }
      // Backend offline — keep the last snapshot on screen.
    }
  }, [query, onSessionExpired])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.hidden) return
      void load()
    }, 10000)
    const onVisibility = () => {
      if (!document.hidden) void load()
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [load])

  const refresh = async () => {
    setSpinning(true)
    await load()
    setSpinning(false)
  }

  const changeStatus = async (lead: Lead, next: PipelineStatus) => {
    setUpdatingId(lead.id)
    try {
      const updated = await api.updateLead(lead.id, { status: next })
      setLeads((prev) =>
        prev ? prev.map((item) => (item.id === updated.id ? updated : item)) : prev,
      )
      setStats(await api.leadStats().catch(() => stats))
      if (
        (filters.status !== 'all' && updated.pipeline_status !== filters.status) ||
        filters.temperature !== 'all'
      ) {
        await load()
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        onSessionExpired()
        return
      }
      await load()
    } finally {
      setUpdatingId(null)
    }
  }

  const handleExport = async () => {
    setExporting(true)
    try {
      const blob = await api.exportLeads(query)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = 'delos-leads.csv'
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        onSessionExpired()
      }
    } finally {
      setExporting(false)
    }
  }

  const resetFilters = () => {
    setFilters(DEFAULT_FILTERS)
    setDebouncedQuery('')
  }

  const list = leads ?? []
  const selected = selectedId === null ? null : list.find((lead) => lead.id === selectedId) ?? null
  const hasActiveFilters =
    filters.temperature !== 'all' ||
    filters.status !== 'all' ||
    filters.city !== 'all' ||
    filters.q.trim() !== ''

  const temperaturePills: Array<{ value: TempFilter; label: string }> = [
    { value: 'all', label: t('crmFilterAll') },
    { value: 'hot', label: t('tempHot') },
    { value: 'warm', label: t('tempWarm') },
    { value: 'cold', label: t('tempCold') },
  ]

  return (
    <div className="flex min-h-screen flex-col bg-delos-cream text-delos-text">
      <header className="border-b border-delos-gold/15 bg-delos-dark-2 text-delos-cream shadow-[0_18px_40px_-26px_rgba(44,34,32,0.9)]">
        <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-4 px-5 py-4 lg:px-12">
          <div className="flex items-center gap-3">
            <img
              src={assetUrl('/images/logo.jpg')}
              alt={t('logoAlt')}
              className="h-10 w-10 rounded-full object-cover ring-1 ring-delos-gold/50"
            />
            <span className="leading-none">
              <span className="block font-serif text-[20px] font-medium tracking-[0.22em] text-delos-cream">
                DELOS
              </span>
              <span className="mt-1 block text-[8.5px] font-medium tracking-[0.4em] text-delos-gold">
                CRM
              </span>
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <span
              className="flex items-center gap-2 rounded-full border border-delos-gold/25 bg-delos-cream/[0.05] px-3.5 py-2 text-[10px] font-medium uppercase tracking-[0.14em] text-delos-cream/80"
              data-testid="hot-lead-indicator"
            >
              <span className="relative flex h-2 w-2">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-delos-copper opacity-60" />
                <span className="relative inline-flex h-2 w-2 rounded-full bg-delos-copper" />
              </span>
              {stats?.hot ?? 0} {t('crmHotIndicator')}
            </span>

            <button
              type="button"
              onClick={() => void refresh()}
              aria-label={t('crmRefresh')}
              title={t('crmRefresh')}
              className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-delos-gold/35 bg-delos-cream/[0.04] text-delos-cream transition-all duration-300 hover:border-delos-gold hover:bg-delos-gold hover:text-delos-dark"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${spinning ? 'animate-spin' : ''}`} />
            </button>

            <button
              type="button"
              onClick={() => void handleExport()}
              disabled={exporting}
              className={HEADER_BUTTON}
            >
              {exporting ? (
                <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Download className="h-3.5 w-3.5" />
              )}
              {exporting ? t('crmExporting') : t('crmExport')}
            </button>

            <button type="button" onClick={() => void onLogout()} className={HEADER_BUTTON}>
              <LogOut className="h-3.5 w-3.5" />
              {t('crmLogout')}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1400px] flex-1 px-5 py-8 lg:px-12 lg:py-12">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-overline text-delos-gold">{t('adminLoginOverline')}</p>
            <h1 className="mt-2.5 font-serif text-4xl font-light leading-none text-delos-text sm:text-5xl">
              {t('crmBrandTitle')}
            </h1>
            <p className="mt-2.5 max-w-xl text-[13px] leading-relaxed text-delos-muted">
              {t('crmBrandSubtitle')}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-muted">
                {t('crmArabicStyle')}
              </span>
              <div
                className="inline-flex rounded-full border border-delos-gold/30 bg-delos-ivory/70 p-1"
                role="group"
                aria-label={t('crmArabicStyle')}
              >
                {(['dialect', 'formal'] as const).map((option) => {
                  const active = arabicStyle === option
                  return (
                    <button
                      key={option}
                      type="button"
                      disabled={savingStyle || arabicStyle === null}
                      onClick={() => void changeArabicStyle(option)}
                      aria-pressed={active}
                      className={`rounded-full px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] transition-colors duration-300 disabled:opacity-60 ${
                        active
                          ? 'bg-delos-dark-2 text-delos-cream'
                          : 'text-delos-muted hover:text-delos-dark'
                      }`}
                    >
                      {option === 'dialect'
                        ? t('crmArabicStyleDialect')
                        : t('crmArabicStyleFormal')}
                    </button>
                  )
                })}
              </div>
              {styleError && (
                <span className="text-[10px] font-medium text-delos-copper">
                  {t('crmArabicStyleError')}
                </span>
              )}
            </div>
            {username && (
              <span className="inline-flex items-center gap-2 rounded-full border border-delos-gold/30 bg-delos-ivory/70 px-3.5 py-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-muted">
                <span className="h-1.5 w-1.5 rounded-full bg-delos-gold" />
                {username}
              </span>
            )}
          </div>
        </div>

        <div className="mt-7 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
          <KpiCard
            label={t('crmKpiTotal')}
            value={stats?.total ?? 0}
            icon={<Users className="h-4 w-4" />}
            tone="gold"
            active={filters.temperature === 'all' && filters.status === 'all'}
            onClick={() => setFilters((prev) => ({ ...prev, temperature: 'all', status: 'all' }))}
          />
          <KpiCard
            label={t('crmKpiHot')}
            value={stats?.hot ?? 0}
            icon={<Flame className="h-4 w-4" />}
            tone="copper"
            active={filters.temperature === 'hot'}
            onClick={() => setFilters((prev) => ({ ...prev, temperature: 'hot', status: 'all' }))}
          />
          <KpiCard
            label={t('crmKpiWarm')}
            value={stats?.warm ?? 0}
            icon={<Thermometer className="h-4 w-4" />}
            tone="gold"
            active={filters.temperature === 'warm'}
            onClick={() => setFilters((prev) => ({ ...prev, temperature: 'warm', status: 'all' }))}
          />
          <KpiCard
            label={t('crmKpiCold')}
            value={stats?.cold ?? 0}
            icon={<Snowflake className="h-4 w-4" />}
            tone="muted"
            active={filters.temperature === 'cold'}
            onClick={() => setFilters((prev) => ({ ...prev, temperature: 'cold', status: 'all' }))}
          />
          <KpiCard
            label={t('crmKpiNew')}
            value={stats?.new ?? 0}
            icon={<Sparkles className="h-4 w-4" />}
            tone="gold"
            active={filters.status === 'new' && filters.temperature === 'all'}
            onClick={() => setFilters((prev) => ({ ...prev, temperature: 'all', status: 'new' }))}
          />
        </div>

        <div
          className={`mt-6 flex flex-wrap items-center gap-3 rounded-2xl border border-delos-dark/[0.07] bg-delos-ivory/55 p-4 backdrop-blur-sm ${CARD_SHADOW}`}
        >
          <div
            className="inline-flex items-center gap-0.5 rounded-full border border-delos-dark/10 bg-delos-cream p-1"
            role="group"
            aria-label="Temperature filter"
          >
            {temperaturePills.map((pill) => (
              <button
                key={pill.value}
                type="button"
                aria-pressed={filters.temperature === pill.value}
                onClick={() => setFilters((prev) => ({ ...prev, temperature: pill.value }))}
                className={`rounded-full px-3.5 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] transition-all duration-300 ${
                  filters.temperature === pill.value
                    ? 'bg-delos-gold text-delos-dark shadow-[0_4px_12px_-4px_rgba(196,154,122,0.8)]'
                    : 'text-delos-muted hover:text-delos-dark'
                }`}
              >
                {pill.label}
              </button>
            ))}
          </div>

          <select
            aria-label="Status filter"
            value={filters.status}
            onChange={(event) =>
              setFilters((prev) => ({ ...prev, status: event.target.value as StatusFilter }))
            }
            className={SELECT_CLASS}
          >
            <option value="all">{t('crmFilterAllStatuses')}</option>
            <option value="new">{t('pipelineNew')}</option>
            <option value="contacted">{t('pipelineContacted')}</option>
            <option value="booked">{t('pipelineBooked')}</option>
            <option value="won">{t('pipelineWon')}</option>
            <option value="lost">{t('pipelineLost')}</option>
          </select>

          <select
            aria-label="City filter"
            value={filters.city}
            onChange={(event) =>
              setFilters((prev) => ({ ...prev, city: event.target.value as CityFilter }))
            }
            className={SELECT_CLASS}
          >
            <option value="all">{t('crmFilterAllCities')}</option>
            <option value="Baghdad">{cityLabel(t, 'Baghdad')}</option>
            <option value="Erbil">{cityLabel(t, 'Erbil')}</option>
            <option value="Sulaymaniyah">{cityLabel(t, 'Sulaymaniyah')}</option>
            <option value="Kirkuk">{cityLabel(t, 'Kirkuk')}</option>
          </select>

          <select
            aria-label="Sort leads"
            value={filters.sort}
            onChange={(event) =>
              setFilters((prev) => ({ ...prev, sort: event.target.value as SortOption }))
            }
            className={SELECT_CLASS}
          >
            <option value="newest">{t('crmSortNewest')}</option>
            <option value="score_desc">{t('crmSortScore')}</option>
            <option value="oldest">{t('crmSortOldest')}</option>
          </select>

          <div className="relative min-w-[190px] flex-1">
            <Search className="pointer-events-none absolute start-3.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-delos-muted/70" />
            <input
              type="text"
              aria-label="Search leads"
              value={filters.q}
              onChange={(event) => setFilters((prev) => ({ ...prev, q: event.target.value }))}
              placeholder={t('crmSearchPlaceholder')}
              className="h-10 w-full rounded-xl border border-delos-dark/10 bg-delos-cream ps-10 pe-3.5 text-[12px] text-delos-text outline-none transition-all duration-300 placeholder:text-delos-muted/60 hover:border-delos-gold/50 focus:border-delos-gold focus:ring-4 focus:ring-delos-gold/15"
            />
          </div>

          <button
            type="button"
            onClick={resetFilters}
            className="inline-flex h-10 items-center gap-1.5 rounded-full border border-delos-dark/10 bg-delos-cream px-4 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-muted transition-all duration-300 hover:border-delos-gold hover:text-delos-dark"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {t('crmResetFilters')}
          </button>
        </div>

        {leads === null ? (
          <div
            className={`mt-6 flex flex-col items-center gap-3 rounded-2xl border border-delos-dark/[0.07] bg-delos-cream px-6 py-16 ${CARD_SHADOW}`}
          >
            <LoaderCircle className="h-5 w-5 animate-spin text-delos-gold" />
            <p className="text-[10px] uppercase tracking-[0.2em] text-delos-muted">
              {t('crmLoading')}
            </p>
          </div>
        ) : list.length === 0 ? (
          <div
            className={`mt-6 rounded-2xl border border-delos-dark/[0.07] bg-delos-cream px-6 py-16 text-center ${CARD_SHADOW}`}
          >
            <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-delos-gold/30 bg-delos-gold/10">
              <Users className="h-5 w-5 text-delos-gold" />
            </span>
            <p className="mx-auto mt-4 max-w-md font-serif text-xl font-light text-delos-text">
              {hasActiveFilters ? t('crmNoResults') : t('crmEmpty')}
            </p>
          </div>
        ) : (
          <>
            {/* Desktop table */}
            <div
              className={`mt-6 hidden overflow-hidden rounded-2xl border border-delos-dark/[0.07] bg-delos-cream md:block ${CARD_SHADOW}`}
            >
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1080px] border-collapse text-[12.5px]">
                  <thead>
                    <tr className="border-b border-delos-dark/[0.07] bg-delos-ivory/70">
                      {[
                        t('colCustomer'),
                        t('crmTemperature'),
                        t('crmScore'),
                        t('colPhone'),
                        t('colCity'),
                        t('crmInterest'),
                        t('colStatus'),
                        t('colCreated'),
                      ].map((col) => (
                        <th
                          key={col}
                          className="whitespace-nowrap px-4 py-3.5 text-start text-[9px] font-semibold uppercase tracking-[0.2em] text-delos-muted"
                        >
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {list.map((lead) => {
                      const intent = Math.max(0, Math.min(100, lead.intent_score ?? 0))
                      const labels = lead.labels ?? []
                      return (
                        <tr
                          key={lead.id}
                          onClick={() => setSelectedId(lead.id)}
                          className="cursor-pointer border-b border-delos-dark/5 transition-colors duration-200 last:border-b-0 hover:bg-delos-ivory/45"
                        >
                          <td className="px-4 py-4">
                            <div className="flex items-center gap-3">
                              <LeadAvatar name={lead.customer_name} />
                              <div>
                                <span className="block font-medium text-delos-text">
                                  {lead.customer_name ?? t('crmVisitor')}
                                </span>
                                <span
                                  className="mt-0.5 block font-mono text-[10px] text-delos-muted/80"
                                  dir="ltr"
                                >
                                  {lead.session_id.slice(0, 8)}
                                </span>
                                {labels.length > 0 && (
                                  <div className="mt-1.5 flex flex-wrap gap-1">
                                    {labels.slice(0, 3).map((label) => (
                                      <span
                                        key={label}
                                        className="rounded-full border border-delos-gold/35 bg-delos-gold/5 px-2 py-px text-[8px] font-medium uppercase tracking-[0.08em] text-delos-muted"
                                      >
                                        {label}
                                      </span>
                                    ))}
                                  </div>
                                )}
                              </div>
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-4 py-4">
                            <TemperatureBadge temperature={lead.temperature} />
                          </td>
                          <td className="whitespace-nowrap px-4 py-4">
                            <div className="flex items-center gap-2">
                              <span
                                className={`w-6 text-[12px] font-medium ${
                                  intent >= 75 ? 'text-delos-copper' : 'text-delos-text'
                                }`}
                              >
                                {intent}
                              </span>
                              <span className="block h-1.5 w-11 overflow-hidden rounded-full bg-delos-dark/10">
                                <span
                                  className={`block h-full rounded-full ${
                                    intent >= 75 ? 'bg-delos-copper' : 'bg-delos-gold'
                                  }`}
                                  style={{ width: `${intent}%` }}
                                />
                              </span>
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-4 py-4">
                            <PhoneActions lead={lead} />
                          </td>
                          <td className="px-4 py-4">
                            <CityChips lead={lead} />
                          </td>
                          <td className="px-4 py-4">
                            <span className="block whitespace-nowrap text-[12px] text-delos-text">
                              {spaceLabel(t, lead.space_type)}
                              {lead.area_sqm ? ` · ${formatArea(lead.area_sqm)}` : ''}
                            </span>
                            <span className="mt-0.5 block whitespace-nowrap text-[10px] text-delos-muted">
                              {styleLabel(t, lead.preferred_style)}
                            </span>
                            <div className="mt-1.5 max-w-[240px]">
                              <InterestChips lead={lead} />
                            </div>
                            {lead.ai_summary && (
                              <span
                                className="mt-1 line-clamp-2 block max-w-[240px] text-[11px] leading-snug text-delos-muted"
                                title={lead.ai_summary}
                              >
                                {lead.ai_summary}
                              </span>
                            )}
                          </td>
                          <td className="whitespace-nowrap px-4 py-4">
                            <PipelineSelect
                              lead={lead}
                              disabled={updatingId === lead.id}
                              onChange={(next) => void changeStatus(lead, next)}
                            />
                          </td>
                          <td className="whitespace-nowrap px-4 py-4 text-[11px] text-delos-muted">
                            {formatDateTime(lead.created_at, lang)}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Mobile cards */}
            <div className="mt-5 space-y-3 md:hidden">
              {list.map((lead) => {
                const intent = Math.max(0, Math.min(100, lead.intent_score ?? 0))
                return (
                  <article
                    key={lead.id}
                    onClick={() => setSelectedId(lead.id)}
                    className={`cursor-pointer rounded-2xl border border-delos-dark/[0.07] bg-delos-cream p-4 transition-all duration-200 active:scale-[0.995] ${CARD_SHADOW}`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-center gap-3">
                        <LeadAvatar name={lead.customer_name} />
                        <div>
                          <p className="font-medium leading-tight text-delos-text">
                            {lead.customer_name ?? t('crmVisitor')}
                          </p>
                          <p className="mt-1 text-[11px] text-delos-muted">
                            {cityLabel(t, lead.city)} · {spaceLabel(t, lead.space_type)}
                            {lead.area_sqm ? ` · ${formatArea(lead.area_sqm)}` : ''}
                          </p>
                          <div className="mt-1.5 flex flex-wrap gap-1">
                            {(lead.cities?.length > 0 || lead.city) && <CityChips lead={lead} />}
                            <InterestChips lead={lead} />
                          </div>
                        </div>
                      </div>
                      <TemperatureBadge temperature={lead.temperature} />
                    </div>

                    {lead.ai_summary && (
                      <p className="mt-3 line-clamp-2 text-[11.5px] leading-relaxed text-delos-muted">
                        {lead.ai_summary}
                      </p>
                    )}

                    <div className="mt-3.5 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-delos-ivory/55 px-3 py-2.5">
                      <PhoneActions lead={lead} />
                      <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-delos-muted">
                        {t('crmScore')}
                        <span
                          className={`font-serif text-[15px] font-normal leading-none ${
                            intent >= 75 ? 'text-delos-copper' : 'text-delos-dark'
                          }`}
                        >
                          {intent}
                        </span>
                      </span>
                    </div>

                    <div className="mt-3.5 flex items-center justify-between gap-3">
                      <PipelineSelect
                        lead={lead}
                        disabled={updatingId === lead.id}
                        onChange={(next) => void changeStatus(lead, next)}
                      />
                      <span className="text-[10px] text-delos-muted">
                        {formatDateTime(lead.created_at, lang)}
                      </span>
                    </div>
                  </article>
                )
              })}
            </div>
          </>
        )}
      </main>

      {selected && <LeadDrawer lead={selected} onClose={() => setSelectedId(null)} />}
    </div>
  )
}
