# GridWise — LLM-Assisted Energy Optimization API

Submission for the **BUP CSE Fest 2026 Online Preliminary** (Bangladesh University of Professionals).
A single HTTP service that reads free-text operator notes with a language model, validates them with
deterministic guardrails, and produces a cost-minimizing 24-hour campus energy schedule.

| Item                   | Value                                                        |
| ---------------------- | ------------------------------------------------------------ |
| Health endpoint        | `GET /health` → `{"status":"ok"}`                            |
| Main endpoint          | `POST /optimize-energy`                                      |
| Language / framework   | Python 3.12+, FastAPI, Pydantic v2                           |
| LLM provider (planned) | Google Gemini API, model `gemma-4-26b-a4b-it` (configurable) |
| Optimizer              | Linear program solved with HiGHS (via SciPy `linprog`)       |
| Port                   | `8000` (binds `0.0.0.0`)                                     |

> **Canonical contract:** if this README disagrees with the official _Problem Statement_, the Problem
> Statement wins. Source documents are in [`docs/`](docs/) and the 10 public worked cases are in
> [`sample_cases/`](sample_cases/).

---

## 1. The problem

A campus has 24 hourly entries of `demand_kwh`, `solar_kwh` and a grid `tariff_bdt_per_kwh`, plus a
battery. Operators also send 1–3 natural-language **operator notes** (for example _"wash the solar
panels from noon to 2 PM, usable solar is about 25%"_). Some notes change the physics of the day,
some are irrelevant. The service must:

1. Interpret every note into exactly one machine-checkable directive (or `no_op`), in note order.
2. Apply the valid directives as hard constraints.
3. Return the 24-hour schedule that minimizes grid electricity cost while respecting all constraints.

## 2. Architecture

```text
 POST /optimize-energy
        │
        ▼
 ┌───────────────────┐   operator_notes   ┌──────────────────────┐
 │ Request validation│ ─────────────────▶ │  LLM interpreter     │  Gemini API (Gemma)
 │ (Pydantic schemas)│                    │  note → JSON directive│
 └───────────────────┘                    └──────────┬───────────┘
                                                     ▼
                                       ┌──────────────────────────┐
                                       │ Deterministic guardrails │  type, note mapping, hours,
                                       │ + hour normalization     │  applies semantics, ranges
                                       └──────────┬───────────────┘
                                                  ▼
                                       ┌──────────────────────────┐
                                       │ Constraint compiler      │  directives → LP constraints
                                       │ + HiGHS 24h LP optimizer │
                                       └──────────┬───────────────┘
                                                  ▼
                                       ┌──────────────────────────┐
                                       │ Independent schedule     │  re-checks balance, battery,
                                       │ verifier + totals        │  directives, neutrality
                                       └──────────┬───────────────┘
                                                  ▼
                                      JSON response (plan, totals)
```

**Role of the LLM:** it only translates language into a structured directive. It never computes the
schedule. Every directive it emits must pass the guardrails before reaching the optimizer, and the
optimizer is deterministic.

### Code layout

```text
app/
├── main.py                      FastAPI factory, safe error handlers (no stack traces leaked)
├── config.py                    Environment-backed settings (secrets as SecretStr)
├── api/                         /health, /optimize-energy, dependency wiring
├── schemas/                     Request, response and strict directive models
├── llm/                         Gemini client, prompts, parser
├── directive_interpretation/    Interpreter protocol, guardrails, hour normalization
├── optimizer/
│   ├── constraints.py           Validates directives against the scenario, compiles constraints
│   ├── solver.py                HiGHS 24-hour LP (HighsEnergyOptimizer)
│   └── validator.py             verify_schedule(): independent constraint replay
└── services/optimization_service.py   Orchestrates interpret → optimize → verify
tests/                           pytest suite
scripts/verify_system.py         End-to-end check against the public sample cases
sample_cases/                    10 public worked cases (references, not the hidden set)
```

## 3. API

### `GET /health`

```json
{ "status": "ok" }
```

### `POST /optimize-energy`

Request:

```text
scenario_id:     string (echoed in the response)
operator_notes:  array[1..3] of non-empty strings
hours:           array[24] of { hour 0..23 (unique), demand_kwh >= 0, solar_kwh >= 0, tariff_bdt_per_kwh >= 0 }
battery:         { capacity_kwh, initial_energy_kwh, minimum_energy_kwh,
                   max_charge_kwh_per_hour, max_discharge_kwh_per_hour }   (all >= 0,
                   minimum_energy_kwh <= initial_energy_kwh <= capacity_kwh)
```

Response:

```text
scenario_id, directive_interpretation[], hourly_plan[24], total_grid_kwh,
total_cost_bdt, peak_grid_kwh, plan_summary
```

Each `hourly_plan` entry: `hour, grid_kwh, solar_used_kwh, battery_action (charge|discharge|idle),
battery_kwh, battery_energy_after_kwh`. Battery energy at hour 23 equals `initial_energy_kwh`
(end-of-day neutrality).

### Supported directives

One `directive_interpretation` entry is returned per note, in `note_index` order.

| `directive_type`          | `applies` | `structured_adjustment`                                                                |
| ------------------------- | --------- | -------------------------------------------------------------------------------------- |
| `solar_reduction`         | `true`    | `{"hours": [...], "factor": 0..1}` (usable fraction remaining; 80 % reduction → `0.2`) |
| `minimum_battery_reserve` | `true`    | `{"hours": [...], "minimum_energy_kwh": number}`                                       |
| `no_charge_window`        | `true`    | `{"hours": [...]}`                                                                     |
| `no_discharge_window`     | `true`    | `{"hours": [...]}`                                                                     |
| `max_grid_window`         | `true`    | `{"hours": [...], "max_grid_kwh": number}`                                             |
| `no_op`                   | `false`   | `null`                                                                                 |

Hours are unique integers `0..23` in ascending order. Windows are start-inclusive, end-exclusive:
"1 PM to 3 PM" → `[13, 14]`.

### Status codes

| Code | Meaning                                                                |
| ---- | ---------------------------------------------------------------------- |
| 200  | Valid optimal schedule                                                 |
| 400  | Malformed JSON body                                                    |
| 422  | Invalid request, invalid directive, or infeasible constraints          |
| 503  | Interpretation pipeline unavailable (controlled; no internals exposed) |
| 500  | Controlled internal error                                              |

## 4. Quickstart (clean machine)

Requires **Python 3.12+** and git.

```bash
git clone <repository-url>
cd GridWise-dry-run-BUP-2026

python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

cp .env.example .env               # Windows PowerShell: Copy-Item .env.example .env
# edit .env and set GEMINI_API_KEY (never commit this file)
```

Start the service:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Health check:


```bash
curl -s http://localhost:8000/health
# {"status":"ok"}
```

Call the main endpoint with a sample request:

```bash
curl -s -X POST http://localhost:8000/optimize-energy \
  -H "Content-Type: application/json" \
  --data @sample_request.json
```

Check error handling:

```bash
curl -s -X POST http://localhost:8000/optimize-energy -H "Content-Type: application/json" -d '{bad'
# 400 {"detail":"Malformed JSON request body."}
```

## 5. Configuration (environment variable names)

Copy `.env.example` to `.env`. Do **not** put real values in the repository.

| Variable                          | Default                                            | Purpose                              |
| --------------------------------- | -------------------------------------------------- | ------------------------------------ |
| `GEMINI_API_KEY`                  | – (required for LLM)                               | Gemini API key. Secret.              |
| `GEMINI_MODEL`                    | `gemma-4-26b-a4b-it`                               | Hosted model identifier              |
| `GEMINI_API_BASE_URL`             | `https://generativelanguage.googleapis.com/v1beta` | Provider base URL                    |
| `GEMINI_TIMEOUT_SECONDS`          | `8`                                                | Per-call LLM timeout (max 8)         |
| `GEMINI_MAX_RETRIES`              | `2`                                                | Bounded retries (max 2)              |
| `GEMINI_MAX_OUTPUT_TOKENS`        | `1024`                                             | Max tokens generated                 |
| `GEMINI_TEMPERATURE`              | `0.0`                                              | Generation temperature               |
| `LLM_RETRY_BASE_DELAY_SECONDS`    | `0.25`                                             | Backoff base                         |
| `LLM_RETRY_MAX_DELAY_SECONDS`     | `2`                                                | Backoff cap                          |
| `LLM_STRUCTURED_OUTPUT`           | `true`                                             | Request JSON-structured model output |
| `HOST` / `PORT`                   | `0.0.0.0` / `8000`                                 | Bind address and port                |
| `ENVIRONMENT`                     | `local`                                            | `local`, `test` or `production`      |
| `LOG_LEVEL`                       | `INFO`                                             | Log verbosity                        |
| `SOLVER_NAME`                     | `HiGHS`                                            | Solver label                         |
| `OPTIMIZATION_TIME_LIMIT_SECONDS` | `10`                                               | Solver time limit                    |

### Gemini model and API format

The model is configurable through `GEMINI_MODEL` (default **`gemma-4-26b-a4b-it`**). The team asked
for Gemma 4 E4B, but the Gemini API hosts only `gemma-4-31b-it` and `gemma-4-26b-a4b-it`; E4B must
be self-hosted (Ollama, llama.cpp, LiteRT-LM) and would need a separate adapter. The client depends
on a provider-neutral text-generation protocol so such an adapter can be added without touching the
interpreter or guardrails. The client never silently switches models.

It uses the Gemini REST `generateContent` method
(`POST {GEMINI_API_BASE_URL}/models/{GEMINI_MODEL}:generateContent`), authenticates with the
`x-goog-api-key` header (never a URL parameter), requests JSON output with
`generationConfig.responseMimeType = application/json` at temperature `0.0`, reads
`candidates[0].content.parts[*].text`, and validates the result with local Pydantic guardrails.

## 6. Testing

Unit and API tests:

```bash
pytest
```

End-to-end check of the optimizer against all 10 public sample cases (energy balance, battery
bounds, directives, neutrality, recalculated totals, cost vs. the reference, latency), plus live
HTTP checks against a running server:

```bash
python scripts/verify_system.py --base-url http://127.0.0.1:8000
```

It covers the health contract, malformed JSON → 400, request/schema validation, every public sample
against the shared Pydantic contracts, guardrails, hour normalization, the optimizer, and the Gemini
client and interpreter (request payload, retries, status mapping, timeouts, secret safety, note
ordering, fail-closed behaviour on invalid LLM output). All provider tests use HTTPX mocks, so they
need no key and make no billable requests.

The public cases are used only as fixtures. No sample output is hard-coded in the application.

## 7. Docker fallback

```bash
docker build -t gridwise-api .
docker run --rm -p 8000:8000 -e GEMINI_API_KEY=<your-key> gridwise-api
curl -s http://localhost:8000/health
```

The image exposes port `8000`, binds `0.0.0.0`, and contains no secrets; pass them at run time.
Registry image reference (fill in before submission): `<registry>/<image>:<exact-tag-or-digest>`.

## 8. Deployment

### Render (Docker, recommended)

Create the service as **Docker** (New → Web Service → Language: Docker, or New → Blueprint using
`render.yaml`). The `Dockerfile` already starts the app with
`uvicorn app.main:app --host 0.0.0.0 --port ${PORT}`, and `render.yaml` sets
`healthCheckPath: /health`. Add `GEMINI_API_KEY` (and any other variables above) as environment
variables in the dashboard.

### Render (native Python runtime)

If you create a plain **Python** service, Render's default start command is
`gunicorn your_application.wsgi`, which fails here with `gunicorn: command not found` (exit 127).
Set these explicitly instead:

- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health Check Path: `/health`
- Environment: `PYTHON_VERSION=3.12.8` plus `GEMINI_API_KEY`

The same image also runs on Google Cloud Run. After deploying, test both endpoints from outside
your network.

## 9. Reliability and security

- Malformed JSON, schema violations, invalid directives and infeasible problems return controlled
  4xx errors; unexpected errors return a generic 500. No stack traces, provider payloads or
  credentials are ever returned.
- Secrets are read only from environment variables; `.env` is git-ignored.
- Request models ignore unknown extra fields; directive models forbid them and use strict types.
  Out-of-range or non-integer hours are rejected, never clamped. Duplicate/unsorted hours are
  repaired deterministically.
- The generated schedule is re-verified by an independent checker before it is returned.
- Only synthetic challenge data is used.

## 10. Current status and known limitations

- **Implemented:** request/response/directive contracts, async Gemini client (timeouts, bounded
  retries, safe errors), prompt and JSON parser, Gemini directive interpreter, deterministic
  guardrails, directive constraint compiler, HiGHS 24-hour optimizer, independent schedule verifier,
  error handling, Dockerfile, `render.yaml`, mocked tests and the end-to-end verification script.
- `POST /optimize-energy` needs a valid `GEMINI_API_KEY`. If the provider is unavailable or returns
  unusable output, the service fails closed with a controlled error instead of inventing a directive.
- Live Gemini calls have not been exercised in this repository's tests (all provider tests are
  mocked); verify with a real key before submission.
- Hosted-model quota, rate limits and availability are the team's responsibility.

## 11. Credits and dependencies

FastAPI, Uvicorn, Pydantic / pydantic-settings, HTTPX, PuLP, SciPy (HiGHS), NumPy; dev tools
pytest, pytest-asyncio, respx. LLM: Google Gemini API / Gemma. AI coding assistants were used during
development; core architecture and logic are the team's own work.

## 12. Evaluation reference

Scoring (100 pts): LLM directive interpretation 25, directive application and constraint
correctness 25, optimization quality 10, API contract 10, performance and reliability 10,
deployment and Docker 10, documentation 10. Targets: `/health` ready within 60 s, each request
under 30 s, p95 latency ≤ 5 s for full latency points. The 3-minute video is used only as a
tie-breaker. See [`docs/`](docs/) for the full guide.
