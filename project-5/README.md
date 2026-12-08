# Seher AI PWA

A mobile-first installable Progressive Web App for Seher AI.

## Current scope
- Responsive chat interface (Bangla/English)
- PWA manifest, app icon, and offline shell cache
- Cloudflare Pages Function at `/api/chat`
- Gemini API key is read only from the server environment; never put it in browser code or Git

## Deploy on Cloudflare Pages
- Connect repository: `iTsAhyan/AhyanCreationsLTD`
- Production branch: `main`
- Framework preset: None
- Build command: leave empty (or `exit 0`)
- Build output directory: `project-5`
- Root directory: `/`

The `functions/api/chat.js` file must be included in the Pages project. If the dashboard configuration does not pick up Functions from a monorepo output folder, use Wrangler with `project-5` as the project directory or configure the Pages root directory as `project-5` and output directory as `.`.

## Required secret
In Cloudflare Pages → Settings → Variables and Secrets, add:
- `GEMINI_API_KEY` — a Gemini API key from Google AI Studio. Mark it as a secret. Never commit it to GitHub.

Then deploy. The chat endpoint uses Gemini 2.5 Flash. Provider free-tier availability, quotas, and pricing can change; check Google AI Studio before relying on free usage.

## Important limitations
This is the first PWA/frontend + Gemini chat milestone. It is not yet connected to an always-on OpenClaw Gateway. OpenClaw requires a separate persistent runtime/host; a static Pages deployment cannot run that Gateway itself. The backend can later be extended to securely proxy to a hosted OpenClaw Gateway and add approved agent tools, memory, and automation.
