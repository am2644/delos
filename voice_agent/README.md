# Phone channel scaffold

This directory is separate from the web chat. A future VPS process can use
`VOICE_SYSTEM_PROMPT` and expose `search_catalog_for_voice` as a Gemini Live
function. The helper calls FastAPI's `/api/internal/catalog/search` using
`VOICE_BACKEND_URL` (default `http://127.0.0.1:8000`) and, if configured,
`VOICE_INTERNAL_API_KEY`. Install `httpx` in the voice process environment.
Set the same internal key on both processes for deployment; without a key the
endpoint accepts only direct loopback connections.

A SIP/media bridge (for example LiveKit or Pipecat) still needs to accept
Navatel calls, negotiate and convert media, connect bidirectional audio to
Gemini Live, and dispatch tool calls. No bridge or deployment is implemented
here; SIP and Gemini settings in the backend are placeholders for integration.
The phone channel supports English (`en`), Arabic (`ar`), and Sorani Kurdish
(`ku`). The caller's language is passed to the catalog helper; Arabic responses
use Modern Standard Arabic, with recognition aliases for Iraqi phrasing. The
endpoint searches only brand, style, and category labels using local aliases.
Unknown terms return no matches; aliases should be expanded based on observed
caller vocabulary. No product-level details are sent to the agent.


For a requested quote, callback, or detailed information, the future agent should
confirm the caller's name, phone, interest, and consent to follow-up, then call
`save_customer_lead_for_voice`. Optional city and preferred style are supported.
The helper posts to `/api/internal/leads` with the same internal authentication;
the endpoint uses the existing `leads` table and the admin `GET /api/leads` listing.
Pass a stable UUID as `call_id` for the whole call so retries update the same lead.
Without one, each request creates a new lead. A timeout does not prove a save failed.
This capture does not dispatch an admin notification or webhook; the existing web
agent dispatches those conditionally based on its separate lead scoring flow.
