import { useEffect, useState } from 'react'
import { X } from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import type { TranslationKey } from '../i18n/translations'
import { api } from '../lib/api'
import { formatArea, formatDateTime, formatMoney } from '../lib/format'
import {
  budgetTierLabel,
  cityLabel,
  interestLabel,
  pipelineStatusLabel,
  spaceLabel,
  styleLabel,
} from '../lib/labels'
import type { Card, ChatMessage, Lead } from '../lib/types'
import TemperatureBadge from './TemperatureBadge'

interface LeadDrawerProps {
  lead: Lead
  onClose: () => void
}

function cardChipLabel(card: Card, t: (key: TranslationKey) => string): string {
  switch (card.type) {
    case 'catalog_card':
      return `${t('drawerCardCatalog')} · ${card.item.brand} ${card.item.name}`
    case 'showroom_card':
      return `${t('drawerCardShowroom')} · ${cityLabel(t, card.data.city)}`
  }
}

function initials(name: string | null): string {
  const parts = (name ?? '').trim().split(/\s+/).filter(Boolean)
  if (!parts.length) return 'V'
  return parts
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('')
}

export default function LeadDrawer({ lead, onClose }: LeadDrawerProps) {
  const { t, lang } = useI18n()
  const [transcript, setTranscript] = useState<ChatMessage[] | null>(null)
  const [transcriptError, setTranscriptError] = useState(false)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = previousOverflow
    }
  }, [onClose])

  useEffect(() => {
    let cancelled = false
    setTranscript(null)
    setTranscriptError(false)
    api
      .history(lead.session_id)
      .then((history) => {
        if (!cancelled) setTranscript(history.messages)
      })
      .catch(() => {
        if (!cancelled) setTranscriptError(true)
      })
    return () => {
      cancelled = true
    }
  }, [lead.session_id])

  const details: Array<{ label: string; value: string; ltr?: boolean }> = [
    { label: t('colPhone'), value: lead.phone ?? '—', ltr: true },
    { label: t('colCity'), value: lead.city ? cityLabel(t, lead.city) : '—' },
    { label: t('colRequirement'), value: spaceLabel(t, lead.space_type) },
    { label: t('colArea'), value: formatArea(lead.area_sqm) },
    { label: t('colStyle'), value: styleLabel(t, lead.preferred_style) },
    {
      label: t('colBudget'),
      value: lead.estimated_budget ? formatMoney(lead.estimated_budget) : '—',
      ltr: true,
    },
    { label: t('intentScore'), value: `${lead.intent_score ?? 0}/100`, ltr: true },
    { label: t('colTier'), value: budgetTierLabel(t, lead.budget_tier) },
    { label: t('colStatus'), value: pipelineStatusLabel(t, lead.pipeline_status) },
    {
      label: t('colShowroom'),
      value: lead.nearest_showroom ? cityLabel(t, lead.nearest_showroom.city) : '—',
    },
    { label: t('colCreated'), value: formatDateTime(lead.created_at, lang) },
    { label: t('drawerSession'), value: `${lead.session_id.slice(0, 8)}…`, ltr: true },
  ]

  const cities = lead.cities && lead.cities.length > 0 ? lead.cities : lead.city ? [lead.city] : []
  const interests = lead.interests ?? []

  return (
    <div className="fixed inset-0 z-50">
      <button
        type="button"
        aria-label={t('drawerClose')}
        onClick={onClose}
        className="absolute inset-0 h-full w-full cursor-default bg-delos-dark-2/55 backdrop-blur-sm"
      />

      <aside className="drawer-panel chat-scroll absolute end-0 top-0 bottom-0 w-full max-w-md overflow-y-auto border-s border-delos-gold/20 bg-delos-dark-2 text-delos-cream shadow-[-30px_0_80px_-30px_rgba(0,0,0,0.65)] sm:rounded-s-3xl">
        <div className="h-1 bg-gradient-to-r from-delos-gold/0 via-delos-gold/80 to-delos-gold/0" />
        <div className="p-6 sm:p-8">
          <div className="flex items-start justify-between gap-4">
            <div className="flex items-start gap-4">
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border border-delos-gold/35 bg-delos-gold/10 font-serif text-[18px] text-delos-gold-light">
                {initials(lead.customer_name)}
              </span>
              <div>
                <p className="text-overline text-delos-gold">{t('drawerTitle')}</p>
                <h2 className="mt-2 font-serif text-[1.9rem] font-light leading-tight text-delos-cream">
                  {lead.customer_name ?? t('crmVisitor')}
                </h2>
                <div className="mt-2.5 flex flex-wrap items-center gap-2">
                  <TemperatureBadge temperature={lead.temperature} onDark />
                  <span className="rounded-full border border-delos-cream/15 bg-delos-cream/[0.06] px-3 py-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-delos-cream/80">
                    {pipelineStatusLabel(t, lead.pipeline_status)}
                  </span>
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label={t('drawerClose')}
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-delos-gold/35 text-delos-cream/80 transition-all duration-300 hover:border-delos-gold hover:bg-delos-gold hover:text-delos-dark"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <section className="mt-7">
            <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-delos-gold/80">
              {t('drawerSummary')}
            </h3>
            <p className="mt-3 rounded-2xl border border-delos-gold/20 bg-delos-cream/[0.04] px-4 py-3.5 font-serif text-[17px] font-light italic leading-relaxed text-delos-cream/90">
              {lead.ai_summary ?? t('drawerNoSummary')}
            </p>
          </section>

          <section className="mt-7">
            <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-delos-gold/80">
              {t('drawerDetails')}
            </h3>
            <dl className="mt-3 grid grid-cols-2 gap-2.5">
              {details.map((detail) => (
                <div
                  key={detail.label}
                  className="rounded-xl border border-delos-cream/[0.07] bg-delos-cream/[0.035] px-3.5 py-3"
                >
                  <dt className="text-[8.5px] font-semibold uppercase tracking-[0.18em] text-delos-cream/45">
                    {detail.label}
                  </dt>
                  <dd
                    className="mt-1.5 text-[13px] text-delos-cream/95"
                    dir={detail.ltr ? 'ltr' : undefined}
                  >
                    {detail.value}
                  </dd>
                </div>
              ))}
            </dl>
          </section>

          {cities.length > 0 && (
            <section className="mt-7">
              <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-delos-gold/80">
                {t('drawerCities')}
              </h3>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {cities.map((city) => (
                  <span
                    key={city}
                    className="rounded-full border border-delos-gold/35 bg-delos-gold/10 px-3 py-1 text-[9px] font-medium uppercase tracking-[0.1em] text-delos-gold-light"
                  >
                    {cityLabel(t, city)}
                  </span>
                ))}
              </div>
            </section>
          )}

          {interests.length > 0 && (
            <section className="mt-7">
              <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-delos-gold/80">
                {t('drawerInterests')}
              </h3>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {interests.map((interest) => (
                  <span
                    key={interest}
                    className="rounded-full border border-delos-cream/20 bg-delos-cream/[0.06] px-3 py-1 text-[9px] font-medium uppercase tracking-[0.1em] text-delos-cream/85"
                  >
                    {interestLabel(interest)}
                  </span>
                ))}
              </div>
            </section>
          )}

          {(lead.labels ?? []).length > 0 && (
            <section className="mt-7">
              <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-delos-gold/80">
                {t('drawerLabels')}
              </h3>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {(lead.labels ?? []).map((label) => (
                  <span
                    key={label}
                    className="rounded-full border border-delos-gold/35 bg-delos-gold/10 px-3 py-1 text-[9px] font-medium uppercase tracking-[0.1em] text-delos-gold-light"
                  >
                    {label}
                  </span>
                ))}
              </div>
            </section>
          )}

          {lead.notes && (
            <section className="mt-7">
              <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-delos-gold/80">
                {t('drawerNotes')}
              </h3>
              <p className="mt-2.5 whitespace-pre-line rounded-2xl border border-delos-cream/[0.07] bg-delos-cream/[0.035] px-4 py-3 text-[12.5px] leading-relaxed text-delos-cream/85">
                {lead.notes}
              </p>
            </section>
          )}

          <section className="mt-7 pb-4">
            <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-delos-gold/80">
              {t('drawerConversation')}
            </h3>
            <div className="mt-3 space-y-3">
              {transcriptError ? (
                <p className="text-xs text-delos-cream/50">{t('drawerTranscriptError')}</p>
              ) : transcript === null ? (
                <p className="text-[10px] uppercase tracking-[0.18em] text-delos-cream/40">
                  {t('crmLoading')}
                </p>
              ) : transcript.length === 0 ? (
                <p className="text-xs text-delos-cream/50">{t('drawerNoConversation')}</p>
              ) : (
                transcript.map((msg) => (
                  <div
                    key={msg.id}
                    className={`max-w-[92%] rounded-2xl px-3.5 py-2.5 text-[12px] leading-relaxed whitespace-pre-line ${
                      msg.role === 'user'
                        ? 'ms-auto rounded-ee-md bg-delos-cream/10 text-delos-cream/90'
                        : 'rounded-es-md border border-delos-gold/20 bg-delos-dark text-delos-cream/85'
                    }`}
                  >
                    {msg.content}
                    {msg.cards.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {msg.cards.map((card, index) => (
                          <span
                            key={index}
                            className="rounded-full border border-delos-gold/30 px-2 py-0.5 text-[8.5px] uppercase tracking-[0.08em] text-delos-gold/90"
                          >
                            {cardChipLabel(card, t)}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </section>
        </div>
      </aside>
    </div>
  )
}
