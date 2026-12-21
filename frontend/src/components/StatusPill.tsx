import { useI18n } from '../i18n/I18nContext'
import { statusLabel } from '../lib/labels'

interface StatusPillProps {
  status: string
  onDark?: boolean
}

export default function StatusPill({ status, onDark = false }: StatusPillProps) {
  const { t } = useI18n()

  const tone = onDark
    ? status === 'vip'
      ? 'border-delos-gold bg-delos-gold text-delos-dark'
      : status === 'hot'
        ? 'border-delos-copper/80 bg-delos-copper/25 text-delos-cream'
        : status === 'qualified'
          ? 'border-delos-cream/40 bg-delos-cream/10 text-delos-cream'
          : 'border-delos-gold/60 bg-delos-gold/15 text-delos-gold-light'
    : status === 'vip'
      ? 'border-delos-dark bg-delos-dark text-delos-gold-light'
      : status === 'hot'
        ? 'border-delos-copper/50 bg-delos-copper/10 text-delos-copper'
        : status === 'qualified'
          ? 'border-delos-dark/25 bg-delos-ivory text-delos-dark'
          : 'border-delos-gold/50 bg-delos-gold/10 text-delos-dark'

  const dot =
    status === 'vip'
      ? onDark
        ? 'bg-delos-dark'
        : 'bg-delos-gold'
      : status === 'hot'
        ? 'bg-delos-copper'
        : status === 'qualified'
          ? onDark
            ? 'bg-delos-cream'
            : 'bg-delos-dark/70'
          : 'bg-delos-gold'

  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-1 text-[9px] font-semibold uppercase tracking-[0.14em] ${tone}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {statusLabel(t, status)}
    </span>
  )
}
