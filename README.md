# GridWise — LLM-Assisted Energy Optimization API

Backend for the **BUP CSE Fest 2026 GridWise** preliminary challenge.

> **Status: Stage 1 — requirements, project skeleton, shared Pydantic contracts.**
> `GET /health` is implemented. `POST /optimize-energy` currently validates the
> request and returns a controlled `503` because the LLM/guardrail/optimizer
> pipeline is intentionally being built in later, tested stages.

## Canonical documents

The official challenge documents are stored in this repository for local
reference:

- `docs/BUP_CSE_FEST_2026_Preliminary_Problem_Statement_GridWise_LLM.pdf` — canonical API, directive, guardrail and optimization specification.
- `docs/BUP_CSE_FEST_2026_Participant_Guide_and_Evaluation_Rubric_GridWise_LLM.pdf` — deployment, scoring, submission and performance rules.
- `sample_cases/BUP_CSE_FEST_2026_Preli_Public_Sample_Cases.json` — the 10 public worked cases.

The public cases are used only as contract fixtures; no sample output is
hard-coded into the application.

## Exact contract implemented in this stage

### `GET /health`

Returns HTTP 200:

```json
{ "status": "ok" }
```

### `POST /optimize-energy` — request

```text
scenario_id: string
operator_notes: array[1..3] of non-empty strings
hours: array[24]
battery: object
```

Each hour entry:

```text
hour: integer 0..23, unique across the 24 entries
demand_kwh: number >= 0
solar_kwh: number >= 0
tariff_bdt_per_kwh: number >= 0
```

Battery object:

```text
capacity_kwh: number >= 0
initial_energy_kwh: number >= 0
minimum_energy_kwh: number >= 0
max_charge_kwh_per_hour: number >= 0
max_discharge_kwh_per_hour: number >= 0
```

Semantic request validation also enforces
`minimum_energy_kwh <= initial_energy_kwh <= capacity_kwh`.

### `POST /optimize-energy` — response

```text
scenario_id: string
directive_interpretation: array, one entry per note in note_index order
hourly_plan: array[24], hours 0..23 in ascending order
total_grid_kwh: number
total_cost_bdt: number
peak_grid_kwh: number
plan_summary: string
```

Directive interpretation entry:

```json
{
  "note_index": 0,
  "applies": true,
  "directive_type": "solar_reduction",
  "structured_adjustment": { "hours": [13, 14], "factor": 0.2 },
  "explanation": "Short explanation."
}
```

Supported directive types and exact adjustment shapes:

| `directive_type` | `applies` | `structured_adjustment` |
| --- | --- | --- |
| `solar_reduction` | `true` | `{"hours": [...], "factor": number}` |
| `minimum_battery_reserve` | `true` | `{"hours": [...], "minimum_energy_kwh": number}` |
| `no_charge_window` | `true` | `{"hours": [...]}` |
| `no_discharge_window` | `true` | `{"hours": [...]}` |
| `max_grid_window` | `true` | `{"hours": [...], "max_grid_kwh": number}` |
| `no_op` | `false` | `null` |

Hour lists must be unique integers `0..23` in ascending order. Windows are
start-inclusive and end-exclusive: 1 PM to 3 PM means `[13, 14]`. For
`solar_reduction`, `factor` is the usable fraction remaining: an 80% reduction
means `factor = 0.2`.

## Important model-provider finding

The team requested **Gemma 4 E4B**. As of the official Gemini API model
documentation, the Gemini API hosts only the two largest Gemma 4 models:

- `gemma-4-31b-it`
- `gemma-4-26b-a4b-it`

The smaller sizes, including E4B, are documented as not hosted and must be run
separately with Ollama, llama.cpp or LiteRT-LM. Therefore:

- the model is configurable through `GEMINI_MODEL`;
- `.env.example` defaults to the hosted `gemma-4-26b-a4b-it`;
- using E4B requires a local/self-hosted OpenAI-compatible adapter, which is not
  part of this Gemini REST client.

This decision needs team confirmation before deployment.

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
├── llm/                            Gemini client, prompts, parser (next stage)
├── directive_interpretation/
│   ├── interpreter.py              Stable interpreter protocol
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

```bash
git clone <repository-url>
cd GridWise-dry-run-BUP-2026

python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Copy the environment template and add a real key locally:

```bash
cp .env.example .env
# edit .env; never commit it
```

Run the API:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Check readiness:

```bash
curl -s http://localhost:8000/health
# {"status":"ok"}
```

Current optimization endpoint behavior while the pipeline is under construction:

```bash
curl -s -X POST http://localhost:8000/optimize-energy \
  -H 'Content-Type: application/json' \
  --data @sample_request.json
# HTTP 503 with a controlled detail message
```

## Tests

```bash
pytest
```

The current suite validates:

- the health contract;
- malformed JSON → HTTP 400;
- request/schema validation;
- every public sample request, interpretation and expected response against the
  shared Pydantic contracts;
- directive type/applies/shape/numeric/hour guardrails at the schema boundary;
- deterministic deduplication/sorting of hour lists.

LLM mocking and provider-failure tests are added with the LLM client stage.

## Implementation plan

1. ✅ Requirement inspection and canonical schema extraction.
2. ✅ Shared Pydantic contracts and project skeleton.
3. Gemini HTTPX client with timeouts, bounded retries, jitter and safe errors.
4. Prompt and JSON parser compatible with the hosted Gemma model.
5. Deterministic guardrails (one entry per note, scenario-specific battery
   limits, directive semantics).
6. Interpretation, paraphrase and provider-failure tests.
7. API integration and controlled error mapping.
8. PuLP/HiGHS optimizer implementing the exact 24-hour energy model.
9. Dockerfile, `render.yaml`, README deployment section and Cloud Run notes.

## Known limitations in this stage

- `/optimize-energy` is not complete; it returns `503` after request validation.
- No live Gemini request has been made in this repository yet.
- No solver has been implemented yet.
- Docker/Render deployment files are not created yet.

## Security

- Secrets come only from environment variables.
- `.env` is ignored by Git.
- API responses never include stack traces, provider payloads or credentials.
- No live campus, utility, billing or personal data is used.
