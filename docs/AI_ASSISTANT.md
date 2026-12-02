# Phase 3 AI financial assistant

All routes require the existing bearer token. A Next.js integration can forward the
token through its existing server-only client. Use the existing API error envelope
and render assistant answers as plain text.

| Method and path | Request | Success |
|---|---|---|
| POST `/api/v1/ai/chat` | See the example below | 200 with `conversation`, assistant `message`, and selected `areas` |
| GET `/api/v1/ai/conversations` | Optional `limit` (1 to 100, default 20) and `offset` (default 0, maximum 10000) | 200 with `items` and `hasMore`, most recently updated first |
| GET `/api/v1/ai/conversations/{conversation_id}` | Optional `limit` (1 to 100, default 50) and `afterSequence` (default 0) | 200 with `conversation`, ordered `messages`, and `hasMore` |
| DELETE `/api/v1/ai/conversations/{conversation_id}` | No body | 204, deletes that conversation and its messages |

A conversation has `id`, `createdAt`, and `updatedAt`. A message has
`sequence`, `role`, `content`, `source`, and `createdAt`. Assistant sources are
`mock` or `openai`; user messages have `source: null`. The source is saved with
the message and remains the same if the backend mode changes. To page a conversation,
pass the last returned sequence as `afterSequence`.

```json
{
  "message": "Where can I reduce spending while staying within my budget?",
  "areas": ["spending", "budgets", "leaks"]
}
```

Omit `conversationId` for a new conversation and supply it to continue one.
`message` accepts 1 to 1200 characters. The default area is `spending`.
Available areas are `spending`, `accounts`, `budgets`, `recurring`, `leaks`,
`forecast`, `health`, `stress_test`, and `digital_twin`. Optional `dateFrom`
and `dateTo` select the spending period subject to the existing analytics bounds.
Stress Test and Digital Twin use validated scenario objects from the existing
contracts. Pass them as `stressTest` and `digitalTwin` alongside their selected
areas. The model does not choose a scenario, an account, or a user ID.

Missing or invalid tokens return 401. Missing and other users' conversations both
return 404. Concurrent turns that loaded the same history can return 409
`AI_CONVERSATION_CHANGED`. Reload the conversation before retrying. Validation
and scenario domain errors follow the existing API conventions. Disabled mode
returns 503 `AI_DISABLED`. OpenAI mode without a nonblank backend key returns
503 `AI_NOT_CONFIGURED`. Provider failures or invalid output return 502 and
timeouts return 504. A failed provider call creates no messages and never
falls back to a mock reply.

## Local configuration

Install the backend requirements in a virtual environment in the Phase 3 worktree.
Point the backend at a separately verified local database and apply Alembic
revision `0005` after the existing revisions. The migration adds conversation and
message tables. Downgrading drops that chat history.

| `AI_PROVIDER_MODE` | Behavior |
|---|---|
| `mock` | Default in development and test. Chat uses a deterministic local preview that explicitly says real AI is unavailable. No API key or external provider request. |
| `disabled` | Default in production. Chat replies are unavailable. Existing history can still be listed, read, or deleted. |
| `openai` | Requires explicit selection and a nonblank backend `OPENAI_API_KEY` accepted by OpenAI. Calls can incur charges. |

For keyless local work, leave the mode unset in development or set
`$env:AI_PROVIDER_MODE = "mock"` before launching FastAPI. A key by itself does
not enable the real provider. Automated tests need no key and mock SDK requests.

For a deliberately enabled OpenAI deployment, configure the backend process
through a secret manager or use a masked local prompt in an authorized session.

```powershell
$assistantKey = Read-Host "OpenAI API key" -AsSecureString
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new("", $assistantKey).Password
Remove-Variable assistantKey
$env:AI_PROVIDER_MODE = "openai"
$env:OPENAI_MODEL = "gpt-4.1-mini"
$env:OPENAI_TIMEOUT_SECONDS = "15"
```

Use a model that supports Responses Structured Outputs. Keep provider debug
logging off for real requests. Close the session or clear the key when finished.

## Data handling

The selected areas determine which summarized facts the backend sends. Raw
transactions, import descriptions, merchant names, account identifiers, and custom
labels stay out of the provider request. The current question and up to six prior
messages, truncated to 600 characters each, are sent as untrusted text. Users can
still type private details into a chat message. In OpenAI mode the provider receives the text and
selected facts with Responses storage disabled using `store=false`. This setting
does not establish a zero-data-retention agreement.

The existing financial services supply the calculations. The provider receives no
tools. The financial snapshot is read-only and ends before the network request.
Only chat messages and conversation metadata are persisted. Chat content can
contain financial facts quoted in the answer. The backend does not save a separate
copy of the provider context. A real AI answer is structurally validated, but its wording
remains model-generated and can misstate a fact. Refer to the existing financial
screens for authoritative figures.
