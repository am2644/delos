# Telephone voice bridge

This standalone service accepts one SIP call at a time and connects PCMU or
PCMA audio to Gemini Live. It uses the existing internal catalog and lead APIs;
the web chat remains independent. The voice instructions support English,
Iraqi Arabic by default (or formal Arabic on request), Sorani Kurdish, and Persian (Farsi). The bridge gives every call a UUID
and reuses it for lead updates.
For follow-up requests, the bridge supplies a usable, non-private SIP caller ID
to Gemini as an unverified callback number. The agent asks the caller to confirm
it or provide a different number; if no caller ID is available it asks for one.
Caller ID alone does not create a lead or a call-history entry.

Install `requirements.txt` in the backend virtual environment, then run from the
project root with `python -m voice_agent.bridge`. Configure `GEMINI_API_KEY`,
`SIP_SERVER`, `SIP_USERNAME`, and `SIP_PASSWORD` in the process environment.
Optional settings: `SIP_PUBLIC_IP`, `SIP_PORT`, `VOICE_SIP_PORT`,
`VOICE_GEMINI_MODEL` (default `gemini-live-1`), `VOICE_BACKEND_URL`, and
`VOICE_INTERNAL_API_KEY`. The internal API accepts direct loopback requests when
no internal key is configured; if a key is set, both services must use it.
Do not commit credentials.

The SIP listener uses UDP 5060 by default; media ports are allocated from the
even UDP ports in 10000–10100. Permit those ports through any host and provider
firewall. The current implementation supports one concurrent call, IPv4, and
PCMU/PCMA; it does not support call transfer, SIP over TLS, SRTP, or renegotiation.
The prompt requests only the four supported languages, but generated speech
cannot be guaranteed to obey language instructions in every response.

Run the isolated tests from the project root with
`backend/.venv/bin/python -m pytest -q voice_agent/tests`. A real phone call is
still necessary to verify the carrier's signaling, NAT, media, and speech flow.
