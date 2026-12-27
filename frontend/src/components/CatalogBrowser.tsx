import { useEffect } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import type { CatalogFilters } from '../lib/types'
import CatalogExplorer from './CatalogExplorer'

interface CatalogBrowserProps {
  initialFilters?: CatalogFilters
  onClose: () => void
}

export default function CatalogBrowser({ initialFilters, onClose }: CatalogBrowserProps) {
  const { t } = useI18n()

  useEffect(() => {
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previousOverflow
    }
  }, [])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return createPortal(
    <div
      className="fixed inset-0 z-[90] flex items-center justify-center bg-delos-dark-2/75 p-0 backdrop-blur-sm sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-label={t('catalogTitle')}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div className="flex h-full w-full max-w-[1400px] flex-col overflow-hidden bg-delos-cream shadow-[0_40px_120px_-30px_rgba(0,0,0,0.8)] sm:h-auto sm:max-h-[92vh] sm:rounded-[6px] sm:border sm:border-delos-gold/35">
        {/* header */}
        <div className="flex items-start justify-between gap-4 border-b border-delos-dark/8 px-5 py-4 sm:px-7 sm:py-5">
          <div className="min-w-0">
            <p className="text-overline text-delos-gold">Delos International</p>
            <h2 className="mt-1 font-serif text-[24px] leading-tight font-medium text-delos-text sm:text-[28px]">
              {t('catalogTitle')}
            </h2>
            <p className="mt-1 hidden text-[11.5px] leading-relaxed text-delos-muted sm:block">
              {t('catalogSubtitle')}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('catalogClose')}
            title={t('catalogClose')}
            autoFocus
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-delos-dark/12 text-delos-muted transition-colors duration-300 hover:border-delos-gold hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <CatalogExplorer initialFilters={initialFilters} />
      </div>
    </div>,
    document.body,
  )
}
