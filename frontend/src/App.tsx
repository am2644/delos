import { useEffect, useState } from 'react'
import AdminPortal from './components/AdminPortal'
import BrandStrip from './components/BrandStrip'
import ConciergeWidget from './components/ConciergeWidget'
import EditorialPanel from './components/EditorialPanel'
import Footer from './components/Footer'
import Header from './components/Header'
import { useI18n } from './i18n/I18nContext'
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

function isAdminPath(pathname: string): boolean {
  const relative =
    APP_BASE_PATH && (pathname === APP_BASE_PATH || pathname.startsWith(`${APP_BASE_PATH}/`))
      ? pathname.slice(APP_BASE_PATH.length) || '/'
      : pathname
  return relative === '/admin' || relative.startsWith('/admin/')
}

function useIsAdminRoute(): boolean {
  const [isAdmin, setIsAdmin] = useState(() => isAdminPath(window.location.pathname))
  useEffect(() => {
    const onPopState = () => setIsAdmin(isAdminPath(window.location.pathname))
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])
  return isAdmin
}

function PublicSite() {
  const [chatOpen, setChatOpen] = useState(false)

  return (
    <div className="flex min-h-screen flex-col bg-delos-cream text-delos-text">
      <AnnouncementStrip />
      <Header />

      <main className="flex-1">
        <EditorialPanel onOpenChat={() => setChatOpen(true)} />
        <BrandStrip />
      </main>

      <ConciergeWidget
        open={chatOpen}
        onOpen={() => setChatOpen(true)}
        onClose={() => setChatOpen(false)}
      />

      <Footer />
    </div>
  )
}

export default function App() {
  const isAdmin = useIsAdminRoute()

  useEffect(() => {
    document.title = isAdmin
      ? 'Delos CRM — Admin Portal'
      : 'Delos International — AI Design Concierge'
  }, [isAdmin])

  return isAdmin ? <AdminPortal /> : <PublicSite />
}
