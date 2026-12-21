import { useState, type FormEvent } from 'react'
import { ArrowLeft, Eye, EyeOff, LoaderCircle, Lock } from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import { ApiError, api } from '../lib/api'
import { APP_HOME_URL, assetUrl } from '../lib/url'

interface AdminLoginProps {
  onAuthenticated: (username: string) => void
}

export default function AdminLogin({ onAuthenticated }: AdminLoginProps) {
  const { t } = useI18n()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (submitting) return
    setError(null)
    setSubmitting(true)
    try {
      const session = await api.adminLogin(username.trim(), password)
      if (session.authenticated) {
        onAuthenticated(session.username ?? username.trim())
        return
      }
      setError(t('adminInvalidCredentials'))
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError(t('adminInvalidCredentials'))
      } else {
        setError(t('adminLoginError'))
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden bg-delos-dark-2 px-5 py-12 text-delos-cream">
      <div
        className="pointer-events-none absolute inset-0 opacity-80"
        style={{
          background:
            'radial-gradient(55rem 30rem at 50% -6%, rgba(196,154,122,0.20), transparent 70%), radial-gradient(40rem 26rem at 85% 110%, rgba(196,154,122,0.08), transparent 70%)',
        }}
      />

      <div className="relative w-full max-w-[26.5rem]">
        <div className="mb-8 flex flex-col items-center gap-3.5">
          <img
            src={assetUrl('/images/logo.jpg')}
            alt={t('logoAlt')}
            className="h-16 w-16 rounded-full object-cover shadow-[0_12px_34px_-10px_rgba(196,154,122,0.55)] ring-1 ring-delos-gold/60"
          />
          <span className="text-center leading-none">
            <span className="block font-serif text-[28px] font-medium tracking-[0.24em] text-delos-cream">
              DELOS
            </span>
            <span className="mt-2 block text-[9px] font-medium tracking-[0.42em] text-delos-gold">
              INTERNATIONAL
            </span>
          </span>
        </div>

        <section className="animate-fade-up overflow-hidden rounded-3xl border border-delos-gold/20 bg-delos-cream text-delos-text shadow-[0_40px_100px_-28px_rgba(0,0,0,0.7)]">
          <div className="h-1 bg-gradient-to-r from-delos-gold/0 via-delos-gold to-delos-gold/0" />
          <div className="p-7 sm:p-9">
            <p className="text-[10px] font-semibold uppercase tracking-[0.3em] text-delos-gold">
              {t('adminLoginOverline')}
            </p>
            <div className="mt-4 flex items-center gap-4">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-delos-gold/35 bg-delos-gold/10 text-delos-gold">
                <Lock className="h-4.5 w-4.5" />
              </span>
              <h1 className="font-serif text-[2rem] font-light leading-tight text-delos-dark">
                {t('adminLoginTitle')}
              </h1>
            </div>
            <p className="mt-4 text-[12.5px] leading-relaxed text-delos-muted">
              {t('adminLoginSubtitle')}
            </p>

            <form onSubmit={submit} className="mt-7 space-y-5">
              <div>
                <label
                  htmlFor="admin-username"
                  className="text-[9.5px] font-semibold uppercase tracking-[0.22em] text-delos-muted"
                >
                  {t('adminUsername')}
                </label>
                <input
                  id="admin-username"
                  type="text"
                  name="username"
                  autoComplete="username"
                  required
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  className="mt-2 h-12 w-full rounded-xl border border-delos-dark/10 bg-delos-ivory/70 px-4 text-[13px] text-delos-text outline-none transition-all duration-300 placeholder:text-delos-muted/50 hover:border-delos-gold/50 focus:border-delos-gold focus:bg-delos-cream focus:ring-4 focus:ring-delos-gold/15"
                  placeholder="admin"
                />
              </div>

              <div>
                <label
                  htmlFor="admin-password"
                  className="text-[9.5px] font-semibold uppercase tracking-[0.22em] text-delos-muted"
                >
                  {t('adminPassword')}
                </label>
                <span className="relative mt-2 block">
                  <input
                    id="admin-password"
                    type={showPassword ? 'text' : 'password'}
                    name="password"
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    className="h-12 w-full rounded-xl border border-delos-dark/10 bg-delos-ivory/70 px-4 pe-12 text-[13px] text-delos-text outline-none transition-all duration-300 placeholder:text-delos-muted/50 hover:border-delos-gold/50 focus:border-delos-gold focus:bg-delos-cream focus:ring-4 focus:ring-delos-gold/15"
                    placeholder="••••••••"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((value) => !value)}
                    aria-label={showPassword ? t('adminHidePassword') : t('adminShowPassword')}
                    title={showPassword ? t('adminHidePassword') : t('adminShowPassword')}
                    className="absolute end-1.5 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg text-delos-muted transition-colors duration-300 hover:bg-delos-dark/5 hover:text-delos-dark"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </span>
              </div>

              {error && (
                <p
                  role="alert"
                  className="rounded-xl border border-delos-copper/35 bg-delos-copper/10 px-4 py-3 text-[12px] leading-relaxed text-delos-copper"
                >
                  {error}
                </p>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="inline-flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-delos-dark px-5 text-[11px] font-semibold uppercase tracking-[0.2em] text-delos-gold-light shadow-[0_14px_30px_-14px_rgba(44,34,32,0.7)] transition-all duration-300 hover:bg-delos-gold hover:text-delos-dark hover:shadow-[0_16px_34px_-12px_rgba(196,154,122,0.65)] active:scale-[0.995] disabled:cursor-wait disabled:opacity-70"
              >
                {submitting ? (
                  <>
                    <LoaderCircle className="h-4 w-4 animate-spin" />
                    {t('adminSigningIn')}
                  </>
                ) : (
                  <>
                    <Lock className="h-3.5 w-3.5" />
                    {t('adminSignIn')}
                  </>
                )}
              </button>
            </form>
          </div>
        </section>

        <div className="mt-6 flex justify-center">
          <a
            href={APP_HOME_URL}
            className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[10px] font-medium uppercase tracking-[0.2em] text-delos-cream/55 transition-colors duration-300 hover:bg-delos-cream/5 hover:text-delos-gold"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            {t('adminBackToConcierge')}
          </a>
        </div>
      </div>
    </main>
  )
}
