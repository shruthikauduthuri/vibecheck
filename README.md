# Smart Log Noise Reducer

Smart Log Noise Reducer is a full-stack React + Python application for triaging uploaded security telemetry. It accepts CSV or JSON logs, classifies each row as `High-Value`, `Low-Value`, or `Noise`, explains the decision, estimates SIEM savings, and exports filtered results.

The app is configured for Vercel deployment. Local development uses a Flask API with an async in-memory job runner, while Vercel Functions use the same shared classification service for upload analysis.

## Stack

- Frontend: Vite, React, Axios, Lucide icons
- Backend: Python, Flask for local API, Vercel Python Functions for hosted API
- Deployment: Vercel (`vercel.json`)
- Classifier: deterministic local heuristic service
- LLM reports: server-side Gemini REST integration using `GEMINI_API_KEY`, with a local fallback report when no key is configured

## Run Locally

Install dependencies:

```bash
npm install
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

Start the frontend and backend together:

```bash
npm run dev
```

The frontend runs at `http://localhost:5173` and proxies `/api` requests to `http://127.0.0.1:5001`.

## API

- `GET /api/health` and `GET /health`
- `POST /api/v1/upload`
- `GET /api/v1/jobs/{job_id}`
- `GET /api/v1/jobs/{job_id}/status`
- `GET /api/v1/jobs/{job_id}/export?format=csv|json&filter=all|high|clean`
- `POST /api/v1/jobs/{job_id}/estimate`
- `POST /api/v1/report`
- `POST /api/v1/jobs/{job_id}/report`

The upload endpoint accepts JSON:

```json
{
  "filename": "security-logs.csv",
  "content": "timestamp,source,severity,event,message\n...",
  "size_bytes": 1234
}
```

## Deploy to Vercel

The repository includes Vercel configuration for the Vite app and Python Functions:

```bash
npx vercel --prod
```

For Gemini-backed reports, add `GEMINI_API_KEY` to the Vercel project environment variables before deploying. Optionally set `GEMINI_MODEL`; the default is `gemini-2.5-flash`.

Keep the detected project settings:

- Build command: `npm run build`
- Output directory: `dist`
- Install command: `npm install`

## Notes

- Files are limited to 5MB and 50,000 rows.
- Local jobs are stored in memory with a one-hour TTL expectation.
- The hosted Vercel upload function returns completed results in a single response to avoid relying on serverless process persistence.
- The Gemini report endpoint only sends aggregate counts, signals, explanations, and confidence scores to the LLM, not full raw log rows.
