import { useEffect } from 'react'
import { Sparkles } from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import type { CatalogFilters } from '../lib/types'
import ConciergeChat from './ConciergeChat'

interface ConciergeWidgetProps {
  open: boolean
  onOpen: () => void
  onClose: () => void
  onOpenCatalog?: (filters?: CatalogFilters) => void
  catalogOpen?: boolean
}

export default function ConciergeWidget({
  open,
  onOpen,
  onClose,
  onOpenCatalog,
  catalogOpen,
}: ConciergeWidgetProps) {
  const { t } = useI18n()

  useEffect(() => {
    if (!open) return
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previousOverflow
    }
  }, [open])

  return (
    <>
      {!open && (
        <button
          type="button"
          onClick={onOpen}
          aria-label={t('launcherTitle')}
          title={t('launcherTitle')}
          className="group fixed end-5 bottom-5 z-40 flex h-[60px] w-[60px] items-center justify-center rounded-full border border-delos-gold/70 bg-linear-to-b from-delos-dark to-delos-dark-2 text-delos-gold-light shadow-[0_16px_44px_-10px_rgba(44,34,32,0.65)] transition-all duration-300 hover:scale-[1.06] hover:border-delos-gold-light focus-visible:ring-2 focus-visible:ring-delos-gold-light focus-visible:outline-none sm:end-6 sm:bottom-6"
        >
          <span className="concierge-pulse pointer-events-none absolute inset-0 rounded-full border border-delos-gold/60" />
          <Sparkles className="relative h-[26px] w-[26px]" strokeWidth={1.8} />
          <span className="pointer-events-none absolute end-full top-1/2 me-3 hidden -translate-y-1/2 rounded-[2px] border border-delos-gold/30 bg-delos-dark-2 px-3 py-1.5 text-[10px] font-medium uppercase tracking-[0.16em] whitespace-nowrap text-delos-cream opacity-0 shadow-lg transition-opacity duration-300 group-hover:opacity-100 group-focus-visible:opacity-100 sm:block">
            {t('launcherTitle')}
          </span>
        </button>
      )}

      {open && (
        <div className="fixed inset-0 z-50 sm:inset-auto sm:end-5 sm:bottom-5">
          <div className="concierge-panel flex h-full w-full flex-col overflow-hidden bg-delos-cream sm:h-[min(780px,calc(100vh-5rem))] sm:w-[500px] sm:rounded-3xl sm:border sm:border-delos-gold/30 sm:shadow-[0_36px_90px_-30px_rgba(44,34,32,0.6)] sm:ring-1 sm:ring-delos-dark/5">
            <ConciergeChat
              onClose={onClose}
              onOpenCatalog={onOpenCatalog}
              catalogOpen={catalogOpen}
            />
          </div>
        </div>
      )}
    </>
  )
}
