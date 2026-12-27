import { useCallback, useEffect, useState } from 'react'
import { useI18n } from '../i18n/I18nContext'
import type { CatalogFilters } from '../lib/types'
import { catalogFiltersFromSearch, catalogUrl } from '../lib/url'
import CatalogExplorer from './CatalogExplorer'

export default function CatalogPage() {
  const { t } = useI18n()
  const [externalFilters, setExternalFilters] = useState<CatalogFilters>(() =>
    catalogFiltersFromSearch(window.location.search),
  )
  const [resetKey, setResetKey] = useState(0)

  useEffect(() => {
    window.scrollTo({ top: 0 })
    const onPopState = () => {
      setExternalFilters(catalogFiltersFromSearch(window.location.search))
      setResetKey((key) => key + 1)
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  const handleFiltersChange = useCallback((next: CatalogFilters) => {
    window.history.replaceState({}, '', catalogUrl(next))
  }, [])

  return (
    <section className="bg-delos-cream">
      <div className="mx-auto max-w-[1400px] px-5 py-12 sm:px-8 lg:px-12 lg:py-16">
        <p className="text-overline text-delos-gold">Delos International</p>
        <h1 className="mt-3 font-serif text-[42px] font-light leading-none text-delos-text sm:text-6xl">
          {t('catalogTitle')}
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-relaxed text-delos-muted">
          {t('catalogSubtitle')}
        </p>
        <div className="mt-8 flex flex-col overflow-hidden rounded-2xl border border-delos-dark/8 bg-delos-cream shadow-[0_2px_24px_-18px_rgba(44,34,32,0.35)] sm:rounded-3xl">
          <CatalogExplorer
            key={resetKey}
            initialFilters={externalFilters}
            onFiltersChange={handleFiltersChange}
          />
        </div>
      </div>
    </section>
  )
}
