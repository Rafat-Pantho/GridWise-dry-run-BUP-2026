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
├── llm/                         Gemini client, prompts, parser (see Status)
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

<<<<<<< HEAD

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
=======

## Gemini model and API format

**Configured model: `gemma-4-26b-a4b-it`.** This is the agreed hosted
substitution for requested Gemma 4 E4B. Google’s Gemma/Gemini API docs list the
hosted Gemma 4 models as `gemma-4-31b-it` and `gemma-4-26b-a4b-it`; smaller
sizes, including E4B, are not hosted through this API and require a local
runtime (Ollama, llama.cpp or LiteRT-LM).

The client uses the official Gemini REST `generateContent` method:

```text
POST https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent
```

Authentication uses the `x-goog-api-key` header, never a URL parameter. Request
includes `contents`, optional `systemInstruction`, and explicit
`generationConfig.temperature` and `generationConfig.maxOutputTokens`. Gemini
JSON mode is requested with `generationConfig.responseMimeType = application/json`;
we do **not** assume schema-constrained structured output support for Gemma.
Response text is read from `candidates[0].content.parts[*].text`, then parsed
and validated by local Pydantic guardrails.

`GEMINI_MODEL` remains configurable. Client consumers depend on a provider-neutral
text-generation protocol, so a separate self-hosted E4B adapter can be added
without changing interpreter/guardrail code. A configured model failure raises
a controlled error; client never silently switches models.

Official docs verified for this stage:

- [Gemma hosted models and generateContent examples](https://ai.google.dev/gemma/docs/core/gemma_on_gemini_api)
- [Gemini API generateContent reference](https://ai.google.dev/api/generate-content)
- [Gemini structured output / JSON mode](https://ai.google.dev/gemini-api/docs/structured-output)

## Architecture

```text
app/
├── main.py                         FastAPI factory and safe error handlers
├── config.py                       Environment-backed settings
├── api/
│   ├── routes.py                   /health and /optimize-energy
│   └── dependencies.py             Settings/service dependencies
├── schemas/
│   ├── request.py                  Request contract
│   ├── response.py                 Response contract
│   └── directives.py               Strict directive discriminated union
├── llm/                            Reusable async Gemini client, prompt, parser
├── directive_interpretation/
│   ├── interpreter.py              Gemini interpreter + stable protocol
│   ├── guardrails.py               Deterministic validation boundary
│   └── normalization.py            Deduplicate/sort hours only
├── optimizer/
│   └── solver.py                   Optimizer protocol and result types
└── services/
    └── optimization_service.py     Orchestration boundary
```

### Validation decisions

- Incoming request models ignore unknown extra fields for judge robustness.
- Directive models **forbid** unknown fields and use Pydantic strict mode.
- Decimal, string, `NaN` and infinite hours are rejected.
- `factor` must be finite and within `[0, 1]`.
- Reserve and grid-cap values must be finite and non-negative. The
  scenario-specific rule `minimum_energy_kwh <= battery.capacity_kwh` is
  enforced by the guardrail layer, which has access to the request battery.
- `no_op` must have `applies = false`, `directive_type = "no_op"` and
  `structured_adjustment = null`.
- Every other directive must have `applies = true`.
- Duplicate/unsorted hours are repaired deterministically before validation;
  out-of-range or non-integer hours are rejected, never clamped.
- The response schema requires exactly one interpretation per contiguous
  `note_index` starting at 0 and an ordered 24-hour plan.

## Local setup

Python 3.12+ is required.

> > > > > > > ecf97fd (Feat. (LLM): Added Gemini directive interpreter)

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

<<<<<<< HEAD
Health check:
=======

Required model configuration: `GEMINI_API_KEY`, `GEMINI_MODEL`.
Request/latency controls: `GEMINI_TIMEOUT_SECONDS`, `GEMINI_MAX_RETRIES`,
`GEMINI_MAX_OUTPUT_TOKENS`, `LLM_RETRY_BASE_DELAY_SECONDS`,
`LLM_RETRY_MAX_DELAY_SECONDS`, `LLM_STRUCTURED_OUTPUT`. Generation temperature
is explicitly `0.0` by default (`GEMINI_TEMPERATURE` can override it).

Run the API:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Check readiness:

> > > > > > > ecf97fd (Feat. (LLM): Added Gemini directive interpreter)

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
| `LLM_TIMEOUT_SECONDS`             | `8`                                                | Per-call LLM timeout (max 25)        |
| `LLM_MAX_RETRIES`                 | `2`                                                | Bounded retries with backoff         |
| `LLM_RETRY_BASE_DELAY_SECONDS`    | `0.25`                                             | Backoff base                         |
| `LLM_RETRY_MAX_DELAY_SECONDS`     | `2`                                                | Backoff cap                          |
| `LLM_STRUCTURED_OUTPUT`           | `true`                                             | Request JSON-structured model output |
| `HOST` / `PORT`                   | `0.0.0.0` / `8000`                                 | Bind address and port                |
| `ENVIRONMENT`                     | `local`                                            | `local`, `test` or `production`      |
| `LOG_LEVEL`                       | `INFO`                                             | Log verbosity                        |
| `SOLVER_NAME`                     | `HiGHS`                                            | Solver label                         |
| `OPTIMIZATION_TIME_LIMIT_SECONDS` | `10`                                               | Solver time limit                    |

### Model / provider note

The team asked for **Gemma 4 E4B**. The Gemini API hosts only the larger Gemma 4 models
(`gemma-4-31b-it`, `gemma-4-26b-a4b-it`); E4B must be self-hosted (Ollama, llama.cpp, LiteRT-LM),
which would need an OpenAI-compatible adapter that this client does not include. The model is
therefore configurable through `GEMINI_MODEL`, defaulting to `gemma-4-26b-a4b-it`. Confirm this
choice before deployment.

## 6. Testing

Unit and API tests:

```bash
pytest
```

They cover the health contract, malformed JSON → 400, request/schema validation, every public
sample against the shared Pydantic contracts, directive guardrails at the schema boundary, hour
normalization, and the optimizer.

<<<<<<< HEAD
End-to-end check of the optimizer against all 10 public sample cases (energy balance, battery
bounds, directives, neutrality, recalculated totals, cost vs. the reference, latency), plus live
HTTP checks against a running server:

```bash
python scripts/verify_system.py --base-url http://127.0.0.1:8000
```

=======

- the health contract;
- malformed JSON → HTTP 400;
- request/schema validation;
- every public sample request, interpretation and expected response against the
  shared Pydantic contracts;
- directive type/applies/shape/numeric/hour guardrails at the schema boundary;
- deterministic deduplication/sorting of hour lists;
- Gemini request payload, response extraction, retries, status mapping,
  timeout/connection failures, secret safety and transport reuse;
- prompt parsing, note ordering, sample interpretation validation and fail-closed
  behavior for invalid LLM output.

All provider tests use HTTPX mocks; tests require no key and make no billable
model requests.

> > > > > > > ecf97fd (Feat. (LLM): Added Gemini directive interpreter)

The public cases are used only as fixtures. No sample output is hard-coded in the application.

<<<<<<< HEAD

## 7. Docker fallback

=======

1. ✅ Requirement inspection and canonical schema extraction.
2. ✅ Shared Pydantic contracts and project skeleton.
3. ✅ Gemini HTTPX client with timeouts, bounded retries, jitter and safe errors.
4. ✅ Prompt, JSON parser and interpreter for hosted Gemma model.
5. ✅ Deterministic guardrails (one entry per note, scenario-specific battery
   limits, directive semantics).
6. ✅ Mocked interpretation and provider-failure tests.
7. API optimization-service integration.
8. PuLP/HiGHS optimizer implementing the exact 24-hour energy model.
9. Dockerfile, `render.yaml`, README deployment section and Cloud Run notes.

> > > > > > > ecf97fd (Feat. (LLM): Added Gemini directive interpreter)

```bash
docker build -t gridwise-api .
docker run --rm -p 8000:8000 -e GEMINI_API_KEY=<your-key> gridwise-api
curl -s http://localhost:8000/health
```

<<<<<<< HEAD
The image exposes port `8000`, binds `0.0.0.0`, and contains no secrets; pass them at run time.
Registry image reference (fill in before submission): `<registry>/<image>:<exact-tag-or-digest>`.
=======

- `/optimize-energy` is not connected to the interpreter yet; it returns `503` after request validation. The app creates and reuses the interpreter/client in lifespan for subsequent service integration.
- No live Gemini request has been made in this repository yet; the model credential is not configured in this environment.
- No solver has been implemented yet.
- Docker/Render deployment files are not created yet.

> > > > > > > ecf97fd (Feat. (LLM): Added Gemini directive interpreter)

## 8. Deployment

`render.yaml` defines a Docker web service (`healthCheckPath: /health`). Set `GEMINI_API_KEY` (and
any other variables above) in the platform's secret settings. The same image runs on Google Cloud
Run. After deploying, test both endpoints from outside your network.

Public base URL (fill in before submission): `<https://your-service.example.com>`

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

- **Implemented:** request/response/directive contracts, guardrail normalization, directive
  constraint compiler, HiGHS 24-hour optimizer, schedule verifier, error handling, Dockerfile,
  `render.yaml`, tests and the end-to-end verification script.
- **Not yet implemented:** the Gemini client, prompts and response parser in `app/llm/` are
  placeholders, and no interpreter is wired into `app/api/dependencies.py`. Until it is,
  `POST /optimize-energy` validates the request and returns a controlled **503**. LLM use for
  `operator_notes` is mandatory for the competition, and hard-coded phrase matching alone is not
  compliant. Wire a `DirectiveInterpreter` (see `app/directive_interpretation/interpreter.py`) before
  submission.
- Live Gemini calls have not been exercised in this repository yet.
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
