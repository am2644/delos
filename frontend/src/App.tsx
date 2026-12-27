import { useCallback, useEffect, useState } from 'react'
import AdminPortal from './components/AdminPortal'
import BrandStrip from './components/BrandStrip'
import CatalogBrowser from './components/CatalogBrowser'
import CatalogPage from './components/CatalogPage'
import ConciergeWidget from './components/ConciergeWidget'
import EditorialPanel from './components/EditorialPanel'
import Footer from './components/Footer'
import Header from './components/Header'
import { useI18n } from './i18n/I18nContext'
import type { CatalogFilters } from './lib/types'
import { APP_BASE_PATH } from './lib/url'

function AnnouncementStrip() {
  const { t } = useI18n()
  return (
    <div className="bg-delos-dark text-delos-cream/65">
      <p className="mx-auto max-w-[1400px] px-4 py-1.5 text-center text-[9px] font-medium uppercase tracking-[0.22em] sm:text-[10px]">
        {t('announcement')}
      </p>
    </div>
  )
}

type PublicRoute = 'home' | 'catalog'
type Route = 'admin' | PublicRoute

function relativePath(pathname: string): string {
  return APP_BASE_PATH && (pathname === APP_BASE_PATH || pathname.startsWith(`${APP_BASE_PATH}/`))
    ? pathname.slice(APP_BASE_PATH.length) || '/'
    : pathname
}

function routeFromPath(pathname: string): Route {
  const relative = relativePath(pathname)
  if (relative === '/admin' || relative.startsWith('/admin/')) return 'admin'
  if (relative === '/catalog' || relative.startsWith('/catalog/')) return 'catalog'
  return 'home'
}

function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => routeFromPath(window.location.pathname))
  useEffect(() => {
    const onPopState = () => setRoute(routeFromPath(window.location.pathname))
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])
  return route
}

function PublicSite({ route }: { route: PublicRoute }) {
  const [chatOpen, setChatOpen] = useState(false)
  const [catalogFilters, setCatalogFilters] = useState<CatalogFilters | null>(null)
  const openCatalog = useCallback(
    (filters?: CatalogFilters) => setCatalogFilters(filters ?? {}),
    [],
  )

  return (
    <div className="flex min-h-screen flex-col bg-delos-cream text-delos-text">
      <AnnouncementStrip />
      <Header onOpenCatalog={() => openCatalog()} />

      <main className="flex-1">
        {route === 'catalog' ? (
          <CatalogPage />
        ) : (
          <>
            <EditorialPanel
              onOpenChat={() => setChatOpen(true)}
              onOpenCatalog={() => openCatalog()}
            />
            <BrandStrip />
          </>
        )}
      </main>

      <ConciergeWidget
        open={chatOpen}
        onOpen={() => setChatOpen(true)}
        onClose={() => setChatOpen(false)}
        onOpenCatalog={openCatalog}
        catalogOpen={catalogFilters !== null}
      />

      {catalogFilters !== null && (
        <CatalogBrowser
          initialFilters={catalogFilters}
          onClose={() => setCatalogFilters(null)}
        />
      )}

      <Footer />
    </div>
  )
}

export default function App() {
  const route = useRoute()

  useEffect(() => {
    document.title =
      route === 'admin'
        ? 'Delos CRM — Admin Portal'
        : route === 'catalog'
          ? 'Catalog — Delos International'
          : 'Delos International — AI Design Concierge'
  }, [route])

  return route === 'admin' ? <AdminPortal /> : <PublicSite route={route} />
}
