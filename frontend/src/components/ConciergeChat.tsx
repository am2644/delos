import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from 'react'
import { ArrowRight, ArrowUp, BookOpen, Loader2, Mic, RotateCcw, X } from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import type { TranslationKey } from '../i18n/translations'
import { ApiError, api } from '../lib/api'
import { formatDateTime } from '../lib/format'
import type { Card, CatalogFilters, CatalogItem } from '../lib/types'
import { catalogUrl } from '../lib/url'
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
const CHIP_KEYS: TranslationKey[] = ['chipLube', 'chipCloset', 'chipShowroom', 'chipBook']

type VoiceState = 'idle' | 'recording' | 'transcribing'

function pickRecorderMimeType(): string | undefined {
  if (typeof MediaRecorder === 'undefined') return undefined
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/ogg;codecs=opus',
    'audio/mp4',
  ]
  return candidates.find((type) => MediaRecorder.isTypeSupported?.(type))
}

function deriveCatalogFilters(cards: Card[]): CatalogFilters {
  const items = cards
    .filter((card): card is Extract<Card, { type: 'catalog_card' }> => card.type === 'catalog_card')
    .map((card) => card.item)
  const common = (pick: (item: CatalogItem) => string | undefined): string | undefined => {
    const values = new Set(items.map((item) => (pick(item) ?? '').trim()).filter(Boolean))
    return values.size === 1 ? Array.from(values)[0] : undefined
  }
  return {
    brand: common((item) => item.brand),
    category: common((item) => item.category),
    style: common((item) => item.style),
    subcategory: common((item) => item.subcategory),
  }
}

function createSessionId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

function getOrCreateSessionId(): string {
  let id = localStorage.getItem(SESSION_KEY)
  if (!id) {
    id = createSessionId()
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

interface ConciergeChatProps {
  onClose?: () => void
  onOpenCatalog?: (filters?: CatalogFilters) => void
  catalogOpen?: boolean
}

export default function ConciergeChat({
  onClose,
  onOpenCatalog,
  catalogOpen = false,
}: ConciergeChatProps) {
  const { t, lang } = useI18n()
  const [sessionId, setSessionId] = useState(getOrCreateSessionId)
  const [messages, setMessages] = useState<UiMessage[]>([])
  const [sending, setSending] = useState(false)
  const [limitReached, setLimitReached] = useState(false)
  const [input, setInput] = useState('')
  const [voiceState, setVoiceState] = useState<VoiceState>('idle')
  const [voiceError, setVoiceError] = useState<string | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const pressedRef = useRef(false)
  const voiceStateRef = useRef<VoiceState>('idle')
  const inputRef = useRef('')

  const updateVoiceState = useCallback((next: VoiceState) => {
    voiceStateRef.current = next
    setVoiceState(next)
  }, [])

  const releaseStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
  }, [])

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
      if (event.key === 'Escape' && !catalogOpen) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose, catalogOpen])

  const send = useCallback(
    async (raw: string) => {
      const text = raw.trim()
      if (!text || sending || voiceStateRef.current !== 'idle') return
      setInput('')
      inputRef.current = ''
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

  const transcribeBlob = useCallback(
    async (blob: Blob) => {
      if (blob.size === 0) {
        updateVoiceState('idle')
        setVoiceError(t('chatVoiceEmpty'))
        return
      }
      updateVoiceState('transcribing')
      try {
        const { text } = await api.transcribe(blob)
        const cleaned = text.trim()
        updateVoiceState('idle')
        if (!cleaned) {
          setVoiceError(t('chatVoiceEmpty'))
          return
        }
        setVoiceError(null)
        const draft = inputRef.current.trim()
        const message = draft ? `${draft}\n${cleaned}` : cleaned
        void send(message)
      } catch {
        updateVoiceState('idle')
        setVoiceError(t('chatVoiceError'))
      }
    },
    [send, t, updateVoiceState],
  )

  const beginRecording = useCallback(async () => {
    if (pressedRef.current || recorderRef.current || voiceStateRef.current !== 'idle') return
    if (sending) return
    if (
      typeof navigator === 'undefined' ||
      typeof navigator.mediaDevices?.getUserMedia !== 'function' ||
      typeof MediaRecorder === 'undefined'
    ) {
      setVoiceError(t('chatVoiceUnsupported'))
      return
    }
    pressedRef.current = true
    setVoiceError(null)

    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
    } catch {
      pressedRef.current = false
      setVoiceError(t('chatVoiceDenied'))
      return
    }

    if (!pressedRef.current) {
      stream.getTracks().forEach((track) => track.stop())
      return
    }

    let recorder: MediaRecorder
    try {
      const mimeType = pickRecorderMimeType()
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
    } catch {
      stream.getTracks().forEach((track) => track.stop())
      pressedRef.current = false
      setVoiceError(t('chatVoiceError'))
      return
    }

    streamRef.current = stream
    chunksRef.current = []
    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) chunksRef.current.push(event.data)
    }
    recorder.onerror = () => {
      recorder.onstop = null
      chunksRef.current = []
      if (recorderRef.current === recorder) recorderRef.current = null
      releaseStream()
      pressedRef.current = false
      updateVoiceState('idle')
      setVoiceError(t('chatVoiceError'))
    }
    recorder.onstop = () => {
      const type = recorder.mimeType || 'audio/webm'
      const blob = new Blob(chunksRef.current, { type })
      chunksRef.current = []
      if (recorderRef.current === recorder) recorderRef.current = null
      releaseStream()
      void transcribeBlob(blob)
    }
    recorderRef.current = recorder
    recorder.start(250)
    updateVoiceState('recording')
  }, [releaseStream, sending, t, transcribeBlob, updateVoiceState])

  const endRecording = useCallback(() => {
    pressedRef.current = false
    const recorder = recorderRef.current
    if (recorder && recorder.state !== 'inactive') recorder.stop()
  }, [])

  useEffect(
    () => () => {
      pressedRef.current = false
      const recorder = recorderRef.current
      if (recorder) {
        recorder.onstop = null
        recorder.ondataavailable = null
        recorder.onerror = null
        if (recorder.state !== 'inactive') recorder.stop()
      }
      streamRef.current?.getTracks().forEach((track) => track.stop())
    },
    [],
  )

  const startNew = () => {
    if (sending || voiceState !== 'idle') return
    const id = createSessionId()
    localStorage.setItem(SESSION_KEY, id)
    setSessionId(id)
    setMessages([])
    setLimitReached(false)
  }

  const onInputChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    setInput(event.target.value)
    inputRef.current = event.target.value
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
          <a
            href={catalogUrl()}
            onClick={(event) => {
              if (
                event.button !== 0 ||
                event.metaKey ||
                event.ctrlKey ||
                event.shiftKey ||
                event.altKey
              ) {
                return
              }
              event.preventDefault()
              if (onOpenCatalog) onOpenCatalog()
              else window.location.assign(catalogUrl())
            }}
            aria-label={t('catalogLink')}
            title={t('catalogLink')}
            className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border border-delos-dark/12 px-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-muted transition-colors duration-300 hover:border-delos-gold hover:bg-delos-gold/10 hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
          >
            <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">{t('navCatalog')}</span>
          </a>
          <button
            type="button"
            onClick={startNew}
            disabled={sending || voiceState !== 'idle'}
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
                {msg.cards.some((card) => card.type === 'catalog_card') && (
                  <div className="mt-2.5">
                    <a
                      href={catalogUrl(deriveCatalogFilters(msg.cards))}
                      onClick={(event) => {
                        if (
                          event.button !== 0 ||
                          event.metaKey ||
                          event.ctrlKey ||
                          event.shiftKey ||
                          event.altKey
                        ) {
                          return
                        }
                        event.preventDefault()
                        const filters = deriveCatalogFilters(msg.cards)
                        if (onOpenCatalog) onOpenCatalog(filters)
                        else window.location.assign(catalogUrl(filters))
                      }}
                      className="inline-flex items-center gap-1.5 rounded-full border border-delos-gold/45 bg-delos-gold/10 px-3.5 py-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-dark transition-colors duration-300 hover:border-delos-gold hover:bg-delos-gold focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
                    >
                      {t('catalogLink')}
                      <ArrowRight className="h-3 w-3 rtl:rotate-180" aria-hidden="true" />
                    </a>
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
              disabled={sending || voiceState !== 'idle'}
              className="shrink-0 rounded-full bg-delos-dark px-4 py-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-gold-light transition-all duration-300 hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none disabled:opacity-40"
            >
              {t('chatStartNew')}
            </button>
          </div>
        )}
        {voiceState !== 'idle' && (
          <div
            role="status"
            className="mb-3 flex items-center gap-2.5 rounded-2xl border border-delos-gold/45 bg-delos-gold/10 px-4 py-2.5 text-[11.5px] text-delos-text"
          >
            <span className="relative flex h-2 w-2 shrink-0">
              {voiceState === 'recording' && (
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-delos-copper opacity-60" />
              )}
              <span
                className={`relative inline-flex h-2 w-2 rounded-full ${
                  voiceState === 'recording' ? 'bg-delos-copper' : 'bg-delos-gold'
                }`}
              />
            </span>
            {voiceState === 'recording' ? t('chatVoiceListening') : t('chatVoiceTranscribing')}
          </div>
        )}
        {voiceError && (
          <div
            role="alert"
            className="mb-3 flex items-start justify-between gap-3 rounded-2xl border border-delos-copper/40 bg-delos-copper/5 px-4 py-2.5 text-[11.5px] leading-relaxed text-delos-copper"
          >
            <span>{voiceError}</span>
            <button
              type="button"
              onClick={() => setVoiceError(null)}
              aria-label={t('chatVoiceDismiss')}
              className="mt-0.5 shrink-0 rounded-full p-0.5 transition-colors hover:bg-delos-copper/10 focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
            >
              <X className="h-3 w-3" aria-hidden="true" />
            </button>
          </div>
        )}
        <div className="chat-scroll -mx-1 flex gap-2 overflow-x-auto px-1 pb-1 sm:flex-wrap sm:overflow-visible sm:pb-0">
          {CHIP_KEYS.map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => void send(t(key))}
              disabled={sending || voiceState !== 'idle'}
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
              type="button"
              disabled={sending || voiceState === 'transcribing'}
              onPointerDown={(event) => {
                if (event.button !== 0) return
                event.preventDefault()
                event.currentTarget.setPointerCapture?.(event.pointerId)
                void beginRecording()
              }}
              onPointerUp={(event) => {
                event.preventDefault()
                endRecording()
              }}
              onPointerCancel={endRecording}
              onLostPointerCapture={endRecording}
              onBlur={endRecording}
              onContextMenu={(event) => event.preventDefault()}
              onKeyDown={(event) => {
                if ((event.key === ' ' || event.key === 'Enter') && !event.repeat) {
                  event.preventDefault()
                  void beginRecording()
                }
              }}
              onKeyUp={(event) => {
                if (event.key === ' ' || event.key === 'Enter') {
                  event.preventDefault()
                  endRecording()
                }
              }}
              aria-label={t('chatVoice')}
              aria-pressed={voiceState === 'recording'}
              title={t('chatVoice')}
              className={`flex h-10 w-10 shrink-0 touch-none items-center justify-center rounded-full border transition-all duration-300 select-none focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none disabled:opacity-40 ${
                voiceState === 'recording'
                  ? 'border-delos-copper bg-delos-copper text-delos-cream shadow-[0_0_0_5px_rgba(196,154,122,0.2)]'
                  : 'border-delos-dark/12 text-delos-muted hover:border-delos-gold hover:bg-delos-gold/10 hover:text-delos-dark'
              }`}
            >
              {voiceState === 'transcribing' ? (
                <Loader2 className="h-[18px] w-[18px] animate-spin" aria-hidden="true" />
              ) : (
                <Mic className="h-[18px] w-[18px]" aria-hidden="true" />
              )}
            </button>
            <button
              type="submit"
              disabled={sending || !input.trim() || voiceState !== 'idle'}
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
