import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from 'react'
import { ArrowUp, RotateCcw, X } from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import type { TranslationKey } from '../i18n/translations'
import { ApiError, api } from '../lib/api'
import { formatDateTime } from '../lib/format'
import type { Card } from '../lib/types'
import CardRenderer from './cards/CardRenderer'

interface UiMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  cards: Card[]
  created_at: string
  isError?: boolean
}

const SESSION_KEY = 'delos_session_id'
const CHIP_KEYS: TranslationKey[] = ['chipLube', 'chipEstimate', 'chipShowroom', 'chipBook']

function getOrCreateSessionId(): string {
  let id = localStorage.getItem(SESSION_KEY)
  if (!id) {
    id = crypto.randomUUID()
    localStorage.setItem(SESSION_KEY, id)
  }
  return id
}

function AssistantShell({ children, time }: { children: ReactNode; time: string | null }) {
  return (
    <div className="flex items-start gap-3">
      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-delos-dark-2 font-serif text-[15px] font-medium text-delos-gold-light ring-1 ring-delos-gold/45">
        D
      </span>
      <div className="min-w-0 max-w-[92%] sm:max-w-[86%]">
        {children}
        {time && (
          <p className="mt-1.5 text-[9.5px] uppercase tracking-[0.14em] text-delos-muted/70">{time}</p>
        )}
      </div>
    </div>
  )
}

function Bubble({ children, error = false }: { children: ReactNode; error?: boolean }) {
  return (
    <div
      className={`w-fit max-w-full rounded-2xl rounded-es-md border px-5 py-4 text-[13.5px] leading-relaxed whitespace-pre-line shadow-[0_1px_2px_rgba(44,34,32,0.03)] ${
        error
          ? 'border-delos-copper/40 bg-delos-copper/5 text-delos-copper'
          : 'border-delos-dark/8 bg-delos-ivory text-delos-text'
      }`}
    >
      {children}
    </div>
  )
}

export default function ConciergeChat({ onClose }: { onClose?: () => void }) {
  const { t, lang } = useI18n()
  const [sessionId, setSessionId] = useState(getOrCreateSessionId)
  const [messages, setMessages] = useState<UiMessage[]>([])
  const [sending, setSending] = useState(false)
  const [limitReached, setLimitReached] = useState(false)
  const [input, setInput] = useState('')
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .history(sessionId)
      .then((history) => {
        if (cancelled) return
        setMessages(
          history.messages.map((msg) => ({
            id: String(msg.id),
            role: msg.role,
            content: msg.content,
            cards: msg.cards ?? [],
            created_at: msg.created_at,
          })),
        )
      })
      .catch(() => {
        if (!cancelled) setMessages([])
      })
    return () => {
      cancelled = true
    }
  }, [sessionId])

  useEffect(() => {
    const el = scrollRef.current
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [messages, sending])

  useEffect(() => {
    if (!onClose) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const send = useCallback(
    async (raw: string) => {
      const text = raw.trim()
      if (!text || sending) return
      setInput('')
      if (textareaRef.current) textareaRef.current.style.height = 'auto'
      setSending(true)
      setMessages((prev) => [
        ...prev,
        {
          id: `u-${Date.now()}`,
          role: 'user',
          content: text,
          cards: [],
          created_at: new Date().toISOString(),
        },
      ])
      try {
        const res = await api.chat({ session_id: sessionId, message: text, language: lang })
        setLimitReached(Boolean(res.session_limit_reached))
        setMessages((prev) => [
          ...prev,
          {
            id: `a-${Date.now()}`,
            role: 'assistant',
            content: res.reply,
            cards: res.cards ?? [],
            created_at: res.created_at,
          },
        ])
      } catch (error) {
        const content =
          error instanceof ApiError && (error.status === 400 || error.status === 429)
            ? error.message
            : t('chatError')
        setMessages((prev) => [
          ...prev,
          {
            id: `e-${Date.now()}`,
            role: 'assistant',
            content,
            cards: [],
            created_at: new Date().toISOString(),
            isError: true,
          },
        ])
      } finally {
        setSending(false)
      }
    },
    [sending, sessionId, lang, t],
  )

  const startNew = () => {
    if (sending) return
    const id = crypto.randomUUID()
    localStorage.setItem(SESSION_KEY, id)
    setSessionId(id)
    setMessages([])
    setLimitReached(false)
  }

  const onInputChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    setInput(event.target.value)
    const el = event.target
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 130)}px`
  }

  const onKeyDown = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void send(input)
    }
  }

  return (
    <div className="flex h-full min-h-0 min-w-0 flex-col bg-delos-cream">
      {/* panel header */}
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-delos-dark/8 px-5 py-4 sm:px-6 sm:py-5">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-delos-dark-2 font-serif text-lg text-delos-gold-light ring-1 ring-delos-gold/45">
            D
          </span>
          <div>
            <h2 className="font-serif text-[22px] font-medium leading-none text-delos-text">
              {t('chatTitle')}
            </h2>
            <p className="mt-1.5 flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.18em] text-delos-muted">
              <span className="relative flex h-1.5 w-1.5">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-delos-gold opacity-60" />
                <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-delos-gold" />
              </span>
              {t('chatOnline')}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={startNew}
            disabled={sending}
            aria-label={t('chatNew')}
            title={t('chatNew')}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-delos-dark/12 text-delos-muted transition-colors duration-300 hover:border-delos-gold hover:bg-delos-gold/10 hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none disabled:opacity-40"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label={t('chatClose')}
              title={t('chatClose')}
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-delos-dark/12 text-delos-muted transition-colors duration-300 hover:border-delos-gold hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {/* messages */}
      <div
        ref={scrollRef}
        aria-live="polite"
        className="chat-scroll min-h-0 flex-1 space-y-7 overflow-y-auto px-5 py-7 sm:px-6"
      >
        {messages.length === 0 && (
          <AssistantShell time={null}>
            <Bubble>{t('chatWelcome')}</Bubble>
          </AssistantShell>
        )}

        {messages.map((msg) => (
          <div key={msg.id} className="animate-fade-up">
            {msg.role === 'user' ? (
              <div className="flex justify-end">
                <div className="max-w-[85%]">
                  <div className="rounded-2xl rounded-ee-md bg-linear-to-b from-delos-dark to-delos-dark-2 px-5 py-3.5 text-[13.5px] leading-relaxed whitespace-pre-line text-delos-cream shadow-[0_10px_26px_-16px_rgba(44,34,32,0.55)]">
                    {msg.content}
                  </div>
                  <p className="mt-1.5 text-end text-[9.5px] uppercase tracking-[0.14em] text-delos-muted/70">
                    {formatDateTime(msg.created_at, lang)}
                  </p>
                </div>
              </div>
            ) : (
              <AssistantShell time={formatDateTime(msg.created_at, lang)}>
                <Bubble error={msg.isError}>{msg.content}</Bubble>
                {msg.cards.length > 0 && (
                  <div className="mt-3 flex flex-col gap-3">
                    {msg.cards.map((card, index) => (
                      <CardRenderer key={`${msg.id}-${index}`} card={card} />
                    ))}
                  </div>
                )}
              </AssistantShell>
            )}
          </div>
        ))}

        {sending && (
          <AssistantShell time={null}>
            <div
              className="inline-flex items-center gap-1.5 rounded-2xl rounded-es-md border border-delos-dark/8 bg-delos-ivory px-5 py-4 shadow-[0_1px_2px_rgba(44,34,32,0.03)]"
              role="status"
              aria-label={t('chatTyping')}
            >
              <span className="typing-dot" />
              <span className="typing-dot" />
              <span className="typing-dot" />
              <span className="ms-2 text-[10px] uppercase tracking-[0.16em] text-delos-muted">
                {t('chatTyping')}
              </span>
            </div>
          </AssistantShell>
        )}
      </div>

      {/* composer */}
      <div className="border-t border-delos-dark/8 bg-delos-cream px-5 pt-4 pb-[max(1.25rem,env(safe-area-inset-bottom))] sm:px-6 sm:pb-5">
        {limitReached && (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-delos-gold/45 bg-delos-gold/10 px-4 py-3">
            <p className="text-[11.5px] leading-relaxed text-delos-text">{t('chatLimitNotice')}</p>
            <button
              type="button"
              onClick={startNew}
              disabled={sending}
              className="shrink-0 rounded-full bg-delos-dark px-4 py-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-gold-light transition-all duration-300 hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none disabled:opacity-40"
            >
              {t('chatStartNew')}
            </button>
          </div>
        )}
        <div className="chat-scroll -mx-1 flex gap-2 overflow-x-auto px-1 pb-1 sm:flex-wrap sm:overflow-visible sm:pb-0">
          {CHIP_KEYS.map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => void send(t(key))}
              disabled={sending}
              className="shrink-0 rounded-full border border-delos-gold/45 bg-delos-cream px-3.5 py-2 text-[10px] font-medium uppercase tracking-[0.12em] text-delos-dark/80 transition-all duration-300 hover:border-delos-gold hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none disabled:opacity-40"
            >
              {t(key)}
            </button>
          ))}
        </div>

        <form
          className="mt-3"
          onSubmit={(event) => {
            event.preventDefault()
            void send(input)
          }}
        >
          <div className="flex items-end gap-2 rounded-2xl border border-delos-dark/12 bg-delos-ivory/60 py-2 ps-4 pe-2 transition-all duration-300 focus-within:border-delos-gold/70 focus-within:bg-delos-ivory focus-within:shadow-[0_0_0_4px_rgba(196,154,122,0.12)]">
            <textarea
              ref={textareaRef}
              value={input}
              onChange={onInputChange}
              onKeyDown={onKeyDown}
              rows={1}
              placeholder={t('chatPlaceholder')}
              aria-label={t('chatPlaceholder')}
              className="chat-scroll max-h-[130px] min-h-[32px] flex-1 resize-none self-center bg-transparent py-1.5 text-sm leading-relaxed text-delos-text outline-none placeholder:text-delos-muted/60"
            />
            <button
              type="submit"
              disabled={sending || !input.trim()}
              aria-label={t('chatSend')}
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-delos-dark text-delos-gold-light transition-all duration-300 hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none disabled:opacity-40 disabled:hover:bg-delos-dark disabled:hover:text-delos-gold-light"
            >
              <ArrowUp className="h-[18px] w-[18px]" />
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
