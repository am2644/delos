import { Clock, MapPin, MessageCircle, Navigation, Phone } from 'lucide-react'
import type { ReactNode } from 'react'
import { useI18n } from '../../i18n/I18nContext'
import type { Showroom } from '../../lib/types'

function InfoRow({
  icon,
  label,
  children,
}: {
  icon: ReactNode
  label: string
  children: ReactNode
}) {
  return (
    <div className="flex items-start gap-3">
      <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-delos-gold/15 text-delos-gold">
        {icon}
      </span>
      <div className="min-w-0">
        <dt className="text-[8.5px] font-semibold uppercase tracking-[0.22em] text-delos-muted">
          {label}
        </dt>
        <dd className="mt-0.5 text-xs leading-relaxed text-delos-text">{children}</dd>
      </div>
    </div>
  )
}

export default function ShowroomCard({ data }: { data: Showroom }) {
  const { t } = useI18n()
  const whatsappUrl = `https://wa.me/${encodeURIComponent(data.whatsapp_number)}?text=${encodeURIComponent(t('waPrefill'))}`
  const directionsUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${data.lat},${data.lng}`)}`

  return (
    <article className="rounded-2xl border border-delos-gold/35 bg-delos-ivory p-5 shadow-[0_2px_12px_-6px_rgba(44,34,32,0.12)]">
      <p className="text-overline text-delos-gold">{t('cardShowroomOverline')}</p>
      <h3 className="mt-2 font-serif text-[26px] font-medium leading-tight text-delos-text">
        {data.name}
      </h3>

      <dl className="mt-4 space-y-3">
        <InfoRow icon={<MapPin className="h-3.5 w-3.5" />} label={t('showroomAddress')}>
          {data.address}
        </InfoRow>
        <InfoRow icon={<Phone className="h-3.5 w-3.5" />} label={t('showroomPhone')}>
          <a
            href={`tel:${data.phone.replace(/\s/g, '')}`}
            dir="ltr"
            className="transition-colors duration-300 hover:text-delos-gold"
          >
            {data.phone}
          </a>
        </InfoRow>
        <InfoRow icon={<Clock className="h-3.5 w-3.5" />} label={t('showroomHours')}>
          {data.working_hours}
        </InfoRow>
      </dl>

      <div className="mt-5 flex flex-wrap gap-2.5">
        <a
          href={whatsappUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-2 rounded-full bg-delos-gold px-5 py-2.5 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-delos-dark shadow-[0_10px_22px_-12px_rgba(196,154,122,0.75)] transition-all duration-300 hover:bg-delos-gold-light"
        >
          <MessageCircle className="h-4 w-4" />
          {t('showroomWhatsApp')}
        </a>
        <a
          href={directionsUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-2 rounded-full border border-delos-dark/15 px-5 py-2.5 text-[10.5px] font-medium uppercase tracking-[0.16em] text-delos-dark transition-all duration-300 hover:border-delos-gold hover:bg-delos-cream"
        >
          <Navigation className="h-3.5 w-3.5 text-delos-gold" />
          {t('showroomDirections')}
        </a>
      </div>
    </article>
  )
}
