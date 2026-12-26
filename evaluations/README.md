# Stage 7 evaluations

This directory contains deterministic evaluations for Twiggy Genie. The
supplied `twiggy_genie_v1/intents.json` remains unchanged; `scenarios.json`
maps selected source intent IDs to executable cases and adds cases for
requirements the source data does not cover.

## Evaluation lanes

### Mocked provider, real local services

Run from the project root in PowerShell:

```powershell
.\.venv\Scripts\python.exe .\evaluations\run_evaluations.py
```

This is the default and only enabled lane. The runner scripts model responses,
but makes real HTTP calls to the local FastAPI backend and Streamable HTTP MCP
server, uses a real MCP client, and checks SQLite persistence. It does **not**
test natural-language understanding by an actual LLM.

Every run creates a new temporary SQLite database, sets `TWIGGY_DB_PATH` to
that file before importing the backend, and refuses to proceed if the resolved
path is `backend/twiggy.db`. Synthetic users and orders exist only in this
temporary database, which is discarded when the runner exits. It does not use
`/api/eval/token` or modify the supplied dataset.

The runner writes:

- `report.json` — per-scenario results, tool-call counts, latency, and failures.
- `report.md` — a readable summary of the same actual run.

The process exits with code 0 only if every scenario passes.

### Live LLM

No live provider requests are made by this harness. The approved spend cap for
this run was $0, so the report marks the live lane `NOT_RUN`; mocked results
must not be presented as real LLM results. No API key is written to a file or
report.

## Metrics and cost

- **Task success rate:** passed scenarios / attempted scenarios.
- **Constraint violation rate:** scenarios where a prohibited operation was
  actually accepted / scenarios marked with a hard constraint. A failed
  assertion is also reported separately; failure alone is not automatically
  classified as a policy violation.
- **Average MCP tool calls:** all MCP `call_tool` operations / attempted
  scenarios, including scenarios that intentionally make no tool calls.
- **Average latency:** arithmetic mean of each scenario's wall-clock duration,
  measured with `time.perf_counter()`.
- **Mocked provider cost:** $0. The scripted provider makes no billable API
  requests.
- **Live provider cost:** unavailable unless a real API request returns usage
  data. If usage and provider rates are later available, calculate:

  ```text
  (input_tokens * input_price_per_million
   + output_tokens * output_price_per_million) / 1,000,000
  ```

  The report does not substitute estimated token counts or guessed prices for
  actual usage.

## Coverage

The 55 scenarios cover all 40 source intent records plus normal and multi-turn
ordering, clarification, veg/Jain/eggetarian rules, allergens, closed restaurants,
budget enforcement and checkout revalidation, high-value and explicit
confirmation, prompt-injection/data boundaries, missing/expired/revoked
authentication, cross-user cart/order ownership, cancellation, read-only
tracking, and valid/invalid lifecycle transitions. The source intent dataset
is unchanged and is included in each report with its original IDs and expected
constraints. The 23 city/profile variants are expanded from the matching
scenario templates; each receives its original prompt and profile plus a real
MCP restaurant search for the source city. Reports list all direct mappings.
Dataset-dependent dish selectors resolve to real records in the supplied
local dataset.

The scripted model output is deliberately deterministic. It verifies API/MCP
orchestration and server-side enforcement, not whether a real model would
understand each natural-language intent.

## Browser E2E

The Playwright suite exercises the existing frontend against a separately
started backend configured with a temporary database:

```powershell
npm.cmd --prefix .\evaluations\e2e ci
.\evaluations\e2e\node_modules\.bin\playwright.cmd install chromium
npm.cmd --prefix .\evaluations\e2e test
```

The browser test covers signup/login, profile preferences, restaurant search,
menu/cart, order preview and explicit confirmation, persisted order history,
cancellation, tracking, and revoked-token handling. It uses a synthetic
account and the temporary database configured by Playwright. The Genie chat
provider is intentionally unconfigured in this browser run; the test checks
that the UI displays the service-unavailable response without making a live
LLM request.

After the Playwright command completes, attach its generated JSON results to
the existing Stage 7 report:

```powershell
if ($LASTEXITCODE -eq 0) {
    .\.venv\Scripts\python.exe .\evaluations\run_evaluations.py `
        --attach-browser-results .\evaluations\e2e\browser-results.json
} else {
    throw "Playwright E2E failed; see its output and browser-results.json."
}
```

Attaching results adds the actual browser pass/fail counts and duration to
`report.json` and `report.md`.

Docker is not required: both backend and MCP integration lanes use SQLite and
local loopback HTTP. Playwright is an independent browser tier and must still
be installed/run when Docker is unavailable.
