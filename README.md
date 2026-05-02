# VibeCheck

VibeCheck is a PRD-driven MVP for translating between standard English and Gen Z or Gen Alpha slang. It includes a Vite + React frontend, a Flask API for local development, and Vercel Python Functions for hosted `/api/translate`, `/api/examples`, `/api/feedback`, and `/api/health` routes.

## Run Locally

Install frontend dependencies:

```bash
npm install
```

Install backend dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

Start the full app:

```bash
npm run dev
```

Or start each side in its own terminal:

```bash
npm run dev:api
npm run dev:frontend
```

The frontend runs at `http://localhost:5173` and proxies `/api` calls to `http://127.0.0.1:5001`.

## Deploy to Vercel

The repo includes `vercel.json` and `/api/*.py` functions, so Vercel can build the Vite app and host the API on the same domain.

```bash
npx vercel login
npx vercel --prod
```

When Vercel asks for project settings, keep the detected Vite defaults:

- Build command: `npm run build`
- Output directory: `dist`
- Install command: `npm install`

The hosted frontend will call same-origin API routes such as `/api/translate`, so no public API URL is required.

## MVP Coverage

- Bidirectional modes: English to Gen Z, English to Gen Alpha, slang to standard English.
- Conversation-aware line preservation with speaker labels.
- Explanation panel with glossary terms and origin notes.
- Copy, share-link, feedback, loading skeleton, first-success confetti, rotating prompts, and character counter.
- Responsive dark UI using the PRD design tokens.

## Notes

The backend currently uses deterministic local demo translation logic so the site works without an AI provider key. The API shape is ready for a Claude integration behind the existing `/api/translate` endpoint.
