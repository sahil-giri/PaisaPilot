# PaisaPilot frontend

Next.js renders the dashboard, accounts, and financial profile using the signed-in user's FastAPI session.

## Run locally

With the backend running on port 8000 against a development database, open PowerShell in `frontend`:

```powershell
npm.cmd ci
npm.cmd run dev -- --webpack
```

Use [the local app](http://localhost:3000). Create an account at `/register` and sign in at `/login`. The dashboard is at `/dashboard`, and Accounts & Profile is at `/settings`.

The default API address is `http://127.0.0.1:8000/api/v1`. For a different backend, set `PAISAPILOT_API_BASE_URL` in the Next server's environment before starting it. The legacy `NEXT_PUBLIC_API_BASE_URL` remains a fallback. The app always calls the API for these features. Keep credentials out of public environment variables.

Next sends the bearer token to FastAPI from the server. Production deployments should use HTTPS so the browser can send the Secure session cookie.

## Checks

```powershell
npm.cmd run lint
.\node_modules\.bin\tsc.cmd --noEmit --incremental false
npm.cmd run build -- --webpack
node --test tests/session.test.mjs
```

The session test starts the built frontend, an in-memory API fixture, and headless Microsoft Edge on loopback. It never calls the real backend or a database. Set `PAISAPILOT_BROWSER_PATH` to use a different Chromium executable.

The Webpack commands are the fallback for Windows environments where the Turbopack CSS worker fails to start. The existing Turbopack commands are still available.
