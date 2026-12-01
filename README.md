# RootSignal

RootSignal helps municipal grievance officers investigate related reports, spot issues that may have returned after closure, and decide where to follow up. Citizens can file and track complaints. Officers can review complaint groups, candidate repeat links and weekly spikes. Administrators manage accounts and reference data and can run analysis.

All data in this project is synthetic and for demonstration only.

## Start on Windows

Install Python 3.11 or 3.12 and Node.js 24 with npm. Open PowerShell in the `RootSignal` folder and run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run-local.ps1
```

The policy setting applies to that PowerShell process. The script creates a Python virtual environment, installs dependencies, builds the frontend, migrates SQLite, seeds synthetic data, runs analysis on first setup, and starts the app. The first setup requires package downloads. Open [RootSignal locally](http://127.0.0.1:8000) after startup. Press Ctrl+C to stop the server. Run the same command to restart. Add `-Analyze` to refresh saved intelligence or `-Update` to reinstall dependencies and rebuild the UI.

### Local synthetic accounts

These defaults are for the local seed only. If your database already contains the accounts, seeding preserves their existing passwords.

| Role | Email | Local-only password |
|---|---|---|
| Citizen | `citizen@rootsignal.demo` | `Citizen-demo-29!` |
| Officer | `officer@rootsignal.demo` | `Officer-demo-29!` |
| Administrator | `admin@rootsignal.demo` | `Admin-demo-29!` |

A fresh seed contains 400 synthetic complaints. The evaluation fixtures include four hidden cause labels and 80 noise reports. The app derives its groups from the complaint text and metadata.

## Run the steps manually

Run from the project root. Omit `.env` for the local defaults. If you need configuration, copy `.env.example` to `.env` and keep the new file private.

```powershell
python -m venv .venv
$RootSignalPython = ".\.venv\Scripts\python.exe"
& $RootSignalPython -m pip install -r requirements.txt
& $RootSignalPython -m backend.app migrate
& $RootSignalPython -m backend.app seed
& $RootSignalPython -m backend.app analyze
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
& $RootSignalPython -m backend.app serve
```

The backend serves both the built UI and the API at port 8000. Check [health](http://127.0.0.1:8000/health) if the app fails to open. If health works but the UI is missing, run the frontend build and check for `frontend/dist/index.html`. If port 8000 is already in use, set `$env:PORT = '8001'` before running `serve` and open that port. If intelligence screens are empty or stale, check that `analyze` completed successfully against the same database used by `serve`, then reload.

## Analysis modes

- **Local, without a key.** The base install can use deterministic word and character hash vectors. Cluster keywords, complaint evidence, repeat candidates, spike rules and similarity checks are computed locally. A cluster without a saved hypothesis shows **Auto-summary unavailable**. Officer confirmation or rejection requires a saved hypothesis.
- **Optional MiniLM.** Add `-InstallModel` to the Windows script, or install `requirements-ml.txt` into the same environment and run `& $RootSignalPython -m backend.app model` to download the pinned weights. Run analysis again before serving. In the default `auto` mode, RootSignal uses the cached local model when available and falls back to hashing. In PowerShell, set `$env:ROOTSIGNAL_EMBEDDING_MODE = 'hash'` to force hashing or use `'minilm'` to require the local model. MiniLM needs a model download at setup and runs locally.
- **Optional Gemini summaries.** RootSignal uses the official Google `google-genai` Python SDK with `gemini-3.6-flash` by default. Set `GEMINI_MODEL` in `.env` to override it. Set `GEMINI_API_KEY` privately in `.env` or the process environment, then rerun analysis. If updating from the earlier provider, run the Windows setup command with `-Update -Analyze` to install the SDK and refresh analysis. The integration sends eligible checked-in synthetic fixture excerpts only, after redaction. A missing key, unavailable provider, or ineligible cluster may leave the generated summary unavailable. A valid cached summary can still be shown for unchanged evidence. See [cluster labeling](backend/app/llm/README.md).

## Tests

Run backend tests from the project root with the local virtual environment:

```powershell
& .\.venv\Scripts\python.exe -m pytest
```

To test the built UI against a disposable SQLite database, build the frontend first. The browser test runner launches its own backend, so put the virtual environment first on the path for this PowerShell session. The Windows test config defaults to the standard Chrome installation. Set `ROOTSIGNAL_CHROME_PATH` if Chrome is installed elsewhere.

```powershell
npm.cmd --prefix frontend run build
$env:Path = "$(Resolve-Path .venv\Scripts);$env:Path"
.\frontend\node_modules\.bin\playwright.cmd test --config e2e/playwright.config.ts
```

## Evaluation

Run the evaluator from the project root.

```powershell
& .\.venv\Scripts\python.exe .\ml\evaluate.py
```

| Measure | Result |
|---|---|
| Cluster purity | 0.900 |
| Adjusted Rand index | 0.683 |
| Normalized mutual information | 0.764 |
| Repeat precision (all) | 1.000 |
| Repeat recall (all) | 0.863 |
| Repeat F1 (all) | 0.926 |
| Embedding mode | hash (fallback, MiniLM not installed) |

Measured on synthetic data with thresholds tuned on the same fixtures, so these are not real-world accuracy figures. Repeat flags are candidates for officer review.

## Optional local Docker setup

With Docker running, use the project’s Compose setup. It runs PostgreSQL and the app together. The first image build downloads Python and Node packages and the pinned MiniLM model.

```powershell
docker compose up --build -d --wait
docker compose exec app python -m backend.app seed
docker compose exec app python -m backend.app analyze
```

Compose binds locally on port 8080 by default. If a local `.env` sets `PORT`, use that value for the browser URL. Run `docker compose down` to stop the services while preserving the database volume.

## Hosted demo

- **Live app** [RootSignal on Render](https://rootsignal-c09p.onrender.com)
- **Code** [Abhiii252007/RootSignal](https://github.com/Abhiii252007/RootSignal)
- **Stack** Render (free tier), Supabase PostgreSQL, and Google Gemini for root-cause summaries.
- **Analysis** The hosted demo uses hash embeddings (`ROOTSIGNAL_EMBEDDING_MODE=hash`). The free instance sleeps when idle, so the first load can take about a minute.

Use `APP_ENV=production`, set `APP_ORIGIN` to the exact HTTPS address, and configure a `JWT_SECRET` of at least 32 characters, a TLS PostgreSQL `DATABASE_URL`, and `SEED_ON_STARTUP=0`. All secrets live in the host's environment settings and are never committed.

## Project notes

[Architecture](docs/ARCHITECTURE.md) · [Database](docs/DB_SCHEMA.md) · [API contract](docs/API_CONTRACT.md) · [Demo script](docs/DEMO_SCRIPT.md) · [Pitch](docs/PITCH.md)
