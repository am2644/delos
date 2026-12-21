import { useCallback, useEffect, useState } from 'react'
import { useI18n } from '../i18n/I18nContext'
import { api } from '../lib/api'
import { assetUrl } from '../lib/url'
import AdminLogin from './AdminLogin'
import CrmView from './CrmView'

type Phase = 'checking' | 'login' | 'dashboard'

export default function AdminPortal() {
  const { t } = useI18n()
  const [phase, setPhase] = useState<Phase>('checking')
  const [username, setUsername] = useState<string | null>(null)

  const checkSession = useCallback(async () => {
    try {
      const session = await api.adminMe()
      if (session.authenticated) {
        setUsername(session.username ?? 'admin')
        setPhase('dashboard')
        return
      }
    } catch {
      // 401 (or backend offline) — show the login screen.
    }
    setPhase('login')
  }, [])

  useEffect(() => {
    void checkSession()
  }, [checkSession])

  const handleAuthenticated = useCallback((name: string) => {
    setUsername(name)
    setPhase('dashboard')
  }, [])

  const handleSessionExpired = useCallback(() => {
    setUsername(null)
    setPhase('login')
  }, [])

  const handleLogout = useCallback(async () => {
    try {
      await api.adminLogout()
    } catch {
      // Clear the UI session even if the request failed.
    }
    setUsername(null)
    setPhase('login')
  }, [])

  if (phase === 'checking') {
    return (
      <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-delos-dark-2 px-6">
        <div
          className="pointer-events-none absolute inset-0 opacity-80"
          style={{
            background:
              'radial-gradient(50rem 28rem at 50% -4%, rgba(196,154,122,0.16), transparent 70%)',
          }}
        />
        <div className="relative flex flex-col items-center gap-4 rounded-3xl border border-delos-gold/20 bg-delos-cream/[0.04] px-10 py-9">
          <img
            src={assetUrl('/images/logo.jpg')}
            alt={t('logoAlt')}
            className="h-14 w-14 rounded-full object-cover ring-1 ring-delos-gold/50"
          />
          <p className="text-[10px] font-medium uppercase tracking-[0.22em] text-delos-cream/55">
            {t('adminCheckingSession')}
          </p>
        </div>
      </main>
    )
  }

  if (phase === 'login') {
    return <AdminLogin onAuthenticated={handleAuthenticated} />
  }

  return (
    <CrmView
      username={username}
      onSessionExpired={handleSessionExpired}
      onLogout={handleLogout}
    />
  )
}
