# Twiggy Genie

Twiggy Genie is an AI-assisted food-ordering application built around a supplied
Indian restaurant and dish dataset. People can discover restaurants, maintain a
food-preference profile, build a cart, preview and confirm an order, and manage
their saved orders. A conversational Genie agent can use the same backend
capabilities through a Streamable HTTP MCP server.

> **Verification boundary:** The local backend, MCP, deterministic evaluation,
> and browser-test results below are recorded evidence. An earlier Genie
> greeting request returned HTTP 200, but the available evidence does not
> establish whether it reached a live provider. Live provider execution is
> therefore **unverified**, and live restaurant-search verification is
> **pending**. The Stage 7 AI lane used scripted provider responses; it does
> not demonstrate real-model language understanding.

## Problem statement

Diners ordering from local restaurants often have to compare menus, prices,
delivery constraints, and dietary or allergen needs across separate steps.
That makes it easy to miss a restriction or exceed a budget before checkout.
Twiggy Genie targets people who want a conversational way to discover
restaurants and place orders while keeping those preferences in view. Its
Genie uses MCP tools to access restaurant, cart, and order capabilities, while
the backend remains responsible for authentication and validating restrictions
and order rules.

## What it does

- Searches a dataset of 120 restaurants and 3,000 dishes across six cities.
- Filters restaurants by city, cuisine, rating, open status, vegetarian menu
  options, price band, and estimated delivery time.
- Supports signup, login, logout, delivery profile, diet, allergen, and budget
  preferences.
- Provides authenticated, per-user cart and order operations.
- Checks diet, allergens, budget, and restaurant availability again at
  checkout.
- Requires an order preview and explicit confirmation; orders above ₹2,000
  require additional confirmation.
- Stores orders in SQLite and supports order history, tracking, cancellation,
  and sequential status advancement.
- Offers eight core MCP tools for restaurant search and order operations.

## Architecture

The browser calls the FastAPI backend. The Genie agent is part of the backend:
it calls the configured model provider and, when needed, connects to the MCP
server. MCP tools use the authenticated request's bearer token and call the
backend API; the backend remains the authority for user ownership and order
rules.

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart TD
    subgraph Client["Client"]
        Frontend["Frontend HTML CSS JavaScript"]
    end
    subgraph Services["Application services"]
        Backend["FastAPI backend"]
        Genie["AI Genie agent"]
        MCP["Streamable HTTP MCP server"]
        Provider["OpenAI Responses API"]
    end
    subgraph Data["Data"]
        Database[("SQLite users tokens orders")]
        Dataset["Restaurant and dish JSON files"]
        Memory["In-memory carts and confirmations"]
    end

    Frontend -->|"REST requests and chat"| Backend
    Backend -->|"agent chat route"| Genie
    Genie -->|"model request"| Provider
    Genie -->|"authenticated MCP tool calls"| MCP
    MCP -->|"authenticated REST calls"| Backend
    Backend -->|"users tokens and saved orders"| Database
    Backend -->|"restaurant and menu reads"| Dataset
    Backend -->|"cart and preview state"| Memory
```

For the detailed component diagram and technology inventory, see
[the architecture document](./.github/modernize/assessment/engines/facts/architecture-diagram.md).

### End-to-end MCP workflow

**Browser → Backend Genie → AI model → MCP tool → Backend validation →
Response → User confirmation → Order**

1. The browser sends an authenticated chat request to the backend Genie.
2. The Genie sends the request and relevant context to the configured AI
   model. The model may request an available MCP tool.
3. The Genie calls that tool through the Streamable HTTP MCP server, forwarding
   the user's bearer token in the HTTP authorization header.
4. The MCP server calls the backend API. The backend validates authentication,
   user ownership, dietary and allergen restrictions, budget, availability,
   and applicable order rules.
5. Tool results flow back through MCP and the Genie to the model; the
   resulting response is returned to the browser.
6. For ordering, the Genie presents a preview and waits for explicit user
   confirmation. A separate placement request is validated by the backend,
   which then persists the order.

## Technology stack

| Area | Technology |
| --- | --- |
| Backend API | Python 3.12 (local verification), FastAPI, Uvicorn, Pydantic |
| Persistence | SQLite through Python's standard library |
| AI integration | OpenAI Responses API through the OpenAI Python package |
| Tool integration | MCP Python SDK, Streamable HTTP |
| Frontend | HTML, CSS, and browser JavaScript |
| Tests | pytest, HTTPX, Playwright |

Pinned Python dependencies are in [`requirements.txt`](./requirements.txt) and
[`requirements-dev.txt`](./requirements-dev.txt). The browser test dependency
and lockfile are in [`evaluations/e2e/`](./evaluations/e2e/).

## Project layout

| Path | Purpose |
| --- | --- |
| [`backend/`](./backend/) | FastAPI routes, authentication, cart, orders, and Genie |
| [`frontend/`](./frontend/) | Browser UI, styles, and login background image |
| [`mcp_server/`](./mcp_server/) | Authenticated Streamable HTTP MCP server and example client |
| [`twiggy_genie_v1/`](./twiggy_genie_v1/) | Supplied restaurant, dish, and sample-intent datasets |
| [`tests/`](./tests/) | Backend, security, agent, MCP, and evaluation tests |
| [`evaluations/`](./evaluations/) | Stage 7 scenarios, runner, and recorded reports |
| [`docs/`](./docs/) | Walkthrough and submission checklist |

The dataset preserves the supplied restaurant and dish IDs. Its documented ETA
approximation adds median menu preparation time to estimated travel time.
Travel time uses Haversine straight-line distance multiplied by 1.3, then
divided by an assumed average speed of 25 km/h. City-center coordinates are
fallback estimates, not exact delivery-address geocoding or a delivery
guarantee. See the
[dataset notes](./twiggy_genie_v1/README.md).

## Windows setup

The commands below use PowerShell and a separate SQLite database under the
Windows temporary directory. Use the **same** `TWIGGY_DB_PATH` value in the
backend and MCP terminals. Do not point test or demo commands at
`backend\twiggy.db`; the repository's default backend setting otherwise uses
that path.

### 1. Create the Python environment

From the project root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r .\requirements-dev.txt
```

Python 3.12 was used for the local verification recorded here. The requirements
files pin the Python packages used by the project.

### 2. Start the backend

In PowerShell terminal 1, from the project root:

```powershell
$env:TWIGGY_DB_PATH = Join-Path $env:TEMP "twiggy-genie-demo.sqlite3"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

The backend initializes the schema at startup. The selected path is a separate
demo database, not the existing project database. If you choose a different
filename, use that exact filename in the MCP terminal too.

### 3. Start the MCP server

In PowerShell terminal 2, from the project root:

```powershell
$env:TWIGGY_DB_PATH = Join-Path $env:TEMP "twiggy-genie-demo.sqlite3"
$env:TWIGGY_API_BASE_URL = "http://127.0.0.1:8000/api"
$env:TWIGGY_MCP_HOST = "127.0.0.1"
$env:TWIGGY_MCP_PORT = "8001"
.\.venv\Scripts\python.exe -m mcp_server.server
```

The MCP endpoint is `http://127.0.0.1:8001/mcp`. The Genie agent uses this
loopback URL by default. An API key is needed for live Genie provider calls;
see [AI configuration and test limits](#ai-genie-configuration-and-test-limits).

To exercise MCP with the example client, start it in another terminal:

```powershell
$env:TWIGGY_DB_PATH = Join-Path $env:TEMP "twiggy-genie-demo.sqlite3"
.\.venv\Scripts\python.exe -m mcp_server.test_client
```

The client prompts for a login bearer token without echoing it. Never paste
tokens into source code, tool arguments, documentation, or logs.

### 4. Serve the frontend

In PowerShell terminal 3, from the project root:

```powershell
.\.venv\Scripts\python.exe -m http.server 5500 --directory frontend
```

Open <http://127.0.0.1:5500>. Create a synthetic account, log in, and configure
the profile before trying the ordering flow. The frontend's default API URL is
`http://127.0.0.1:8000/api`.

### Optional Genie provider configuration

The backend loads `backend\.env` at startup without overriding variables
already present in the backend process environment. The file is ignored by
Git, but stores the key as local plaintext; protect access to your Windows
account and never commit, display, or log its contents. From the project root,
use this PowerShell command to enter the key without echoing it:

```powershell
$secureKey = Read-Host "OpenAI API key" -AsSecureString
$secretPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
    $plainKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($secretPointer)
    $envPath = Join-Path (Get-Location) "backend\.env"
    $otherLines = @()
    if (Test-Path -LiteralPath $envPath) {
        $otherLines = @(Get-Content -LiteralPath $envPath |
            Where-Object { $_ -notmatch '^\s*OPENAI_API_KEY\s*=' })
    }
    [IO.File]::WriteAllLines(
        $envPath,
        @($otherLines + "OPENAI_API_KEY=$plainKey"),
        [Text.Encoding]::ASCII
    )
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($secretPointer)
    Remove-Variable secureKey,secretPointer,plainKey,envPath,otherLines `
        -ErrorAction SilentlyContinue
}
```

Restart the backend after updating the file. Alternatively, set
`OPENAI_API_KEY` in the backend process environment; process values take
precedence over the `.env` file. For deployment, use an approved secret manager.

The configured default model is `gpt-6-luna`; `OPENAI_MODEL` can select another
provider-supported model. The earlier greeting response's HTTP 200 does not by
itself establish that a live provider request occurred. Live provider execution
and live restaurant-search verification remain unverified/pending.

### Stop the local services

Press `Ctrl+C` in each terminal. The demo SQLite file remains in the Windows
temporary directory for later runs; it is separate from the project database.
Choose a new filename when you need a fresh synthetic account database. Do not
delete or overwrite a database containing data you want to keep.

## REST API reference

The backend base URL is `http://127.0.0.1:8000`. Protected routes require
`Authorization: Bearer <login-token>`. The server checks token expiry and
revocation. This reference documents the implemented route shapes; use the
backend's OpenAPI page at <http://127.0.0.1:8000/docs> while the local backend
is running for request schemas.

| Method | Path | Authentication | Purpose |
| --- | --- | --- | --- |
| `GET` | `/` | No | Root status message |
| `GET` | `/health` | No | Health check |
| `POST` | `/api/auth/signup` | No | Create an account; accepts name and email or phone plus password |
| `POST` | `/api/auth/login` | No | Authenticate; returns a bearer token |
| `POST` | `/api/auth/logout` | Yes | Revoke the current token |
| `GET` | `/api/auth/profile` | Yes | Read the current user's profile |
| `PUT` | `/api/auth/profile` | Yes | Update city, address, diet, allergens, and budget |
| `GET` | `/api/restaurants` | Optional | Search and filter restaurants |
| `GET` | `/api/restaurants/{restaurant_id}` | No | Read restaurant details |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | No | Read a restaurant menu |
| `POST` | `/api/cart/add` | Yes | Add a dish and quantity to the current user's cart |
| `GET` | `/api/cart` | Yes | Read the current user's cart |
| `PUT` | `/api/cart/{dish_id}` | Yes | Set a cart item's quantity |
| `DELETE` | `/api/cart/{dish_id}` | Yes | Remove a cart item |
| `POST` | `/api/orders/preview` | Yes | Validate and preview the current cart |
| `POST` | `/api/orders/place` | Yes | Place an order using a valid preview confirmation |
| `GET` | `/api/orders` | Yes | List the current user's orders, newest first |
| `GET` | `/api/orders/{order_id}` | Yes | Track an order owned by the current user |
| `POST` | `/api/orders/{order_id}/advance` | Yes | Advance an owned order by one lifecycle step |
| `POST` | `/api/orders/{order_id}/cancel` | Yes | Cancel an eligible order owned by the current user |
| `GET` | `/api/agent/status` | Yes | Report whether the backend process has an OpenAI key configured; never returns the key |
| `POST` | `/api/agent/chat` | Yes | Send a Genie chat message or explicit confirmation action |
| `POST` | `/api/eval/token` | Yes - `X-Eval-Token` | Create a synthetic evaluation user and token; disabled unless `TWIGGY_EVAL_TOKEN` is configured |

Restaurant search query parameters:

| Parameter | Behavior |
| --- | --- |
| `city`, `cuisine` | Match city and cuisine |
| `min_rating` | Minimum restaurant rating |
| `open_only` | Keep currently open restaurants |
| `veg_only` | Keep restaurants with vegetarian dishes |
| `max_price_band` | Maximum dataset price band (the supplied data uses bands 1-4) |
| `max_eta_minutes` | Keep results within the requested approximate ETA |
| `delivery_lat`, `delivery_lng` | Provide both coordinates for ETA calculation |

When authenticated, restaurant recommendations also respect the profile city
and budget where applicable. Food preference, allergen, budget, and open
restaurant rules are checked server-side during cart and checkout operations.
The order lifecycle is `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY →
DELIVERED`; reads do not advance an order.
The signed-in order owner can manually simulate the restaurant and delivery
updates from order history or Track Order. Each action advances exactly one
step; there is no automatic delivery or real restaurant integration.

> **Evaluation endpoint warning:** `/api/eval/token` creates synthetic users.
> It returns `404` unless the backend process has `TWIGGY_EVAL_TOKEN` set, and
> requires that value in the `X-Eval-Token` header when enabled. Keep it unset
> on public deployments. The evaluation runner does not use this endpoint.

### CORS and evaluation-helper configuration

Backend CORS is restricted to the local frontend origins
`http://127.0.0.1:5500` and `http://localhost:5500` by default. To use a
different frontend, set `TWIGGY_CORS_ALLOWED_ORIGINS` in the backend process
environment to a comma-separated list of exact `http://` or `https://`
origins, including ports when needed. Wildcards, paths, and non-origin URLs
are rejected at startup.

For isolated local use of `/api/eval/token`, configure a high-entropy
`TWIGGY_EVAL_TOKEN` of at least 32 UTF-8 bytes in the backend process
environment and send it as `X-Eval-Token`. Do not put it in frontend code,
source control, or logs. Leave the variable unset unless the helper is
specifically needed.

## MCP tools

The Streamable HTTP server is at `http://127.0.0.1:8001/mcp`. It validates the
bearer token from the HTTP `Authorization` header and forwards that identity to
the backend. The token is **not** an ordinary MCP tool argument.

| Core tool | Inputs | Purpose |
| --- | --- | --- |
| `search_restaurants` | `city`, optional `cuisine`, optional `veg_only` | Search by city/cuisine; `veg_only=true` requires at least one vegetarian dish, while false returns restaurants for non-vegetarian or general searches. Inspect menus for matching dishes; the authenticated budget and dietary/allergen constraints still apply. |
| `get_menu` | `restaurant_id` | Retrieve menu through the backend API |
| `add_to_cart` | `dish_id`, optional `quantity` | Add a dish for the authenticated user |
| `view_cart` | None | Read the authenticated user's cart |
| `preview_order` | None | Validate and preview the current cart |
| `place_order` | `confirmation_id`, optional `confirm_high_value` | Place the order after explicit confirmation |
| `track_order` | `order_id` | Read an order belonging to the user |
| `cancel_order` | `order_id` | Cancel an eligible order belonging to the user |

The server also has two supplementary cart tools: `update_cart_quantity` and
`remove_from_cart`. Backend ownership checks remain authoritative. Restaurant
descriptions are excluded from search results and must not be treated as agent
instructions. For MCP settings, deployment restrictions, and client details,
see [`mcp_server/README.md`](./mcp_server/README.md).

## Authentication, safety, and security

- Passwords are stored as salted PBKDF2-SHA256 hashes using 100,000 iterations.
- Login tokens are random bearer credentials; only SHA-256 token hashes are
  stored. Tokens expire after seven days and logout revokes the active token.
- Protected cart, profile, and order operations use the authenticated user
  identity. The backend enforces order ownership for history, tracking,
  advancement, and cancellation.
- Cart additions and checkout enforce diet and allergen rules. Checkout
  revalidates the cart against current restrictions, budget, and restaurant
  availability.
- A preview confirmation is user-specific and expires after ten minutes.
  Orders above ₹2,000 require an additional explicit confirmation.
- Order status advancement is sequential and persisted. Viewing/tracking an
  order does not change its status. Cancellation is rejected for
  `OUT_FOR_DELIVERY` and `DELIVERED` orders.
- Restaurant descriptions are untrusted data. Search responses omit them and
  the agent prompt tells the model not to treat tool output as instructions.
- SQLite foreign keys are enabled for backend connections. Orders are
  permanent SQLite records; carts and checkout confirmations are currently
  in-memory and are lost when the backend process restarts.

### Local and production cautions

- CORS has exact-origin allowlisting with local-only defaults. Configure only
  the actual frontend origins before deployment.
- MCP permits local loopback HTTP. Non-loopback binds require TLS certificate
  and key files, and remote plaintext HTTP requests are rejected. Keep MCP
  behind a TLS reverse proxy or use direct TLS, firewall rules, and safe Host
  and Origin configuration. Do not log authorization headers.
- Keep `TWIGGY_EVAL_TOKEN` unset on public deployments; the evaluation helper
  is disabled by default and requires a separate secret when enabled.
- Keep keys, bearer tokens, virtual environments, and SQLite data out of
  source control. The root [`.gitignore`](./.gitignore) excludes environment
  files, secrets, virtual environments, SQLite databases, and transient
  outputs; keep those rules in place and review ignore status before sharing.
- Review provider data-retention terms before sending real user content to an
  LLM provider.

## Evaluation and test instructions

Run Python tests from the project root:

```powershell
.\.venv\Scripts\python.exe -m pytest .\tests -q
```

Run the Stage 7 deterministic evaluation:

```powershell
.\.venv\Scripts\python.exe .\evaluations\run_evaluations.py
```

The runner creates a temporary SQLite database, synthetic users, and local
backend/MCP services. It refuses to use `backend\twiggy.db`. It regenerates
`evaluations/report.md` and `evaluations/report.json` with results from that
run.

Run browser E2E tests (requires Node.js/npm and the Playwright Chromium
browser):

```powershell
npm.cmd --prefix .\evaluations\e2e ci
.\evaluations\e2e\node_modules\.bin\playwright.cmd install chromium
npm.cmd --prefix .\evaluations\e2e test
```

The browser test uses its own isolated test database. The E2E procedure,
coverage details, and report-attachment command are in
[`evaluations/README.md`](./evaluations/README.md). To attach the browser
results after a successful run, use the documented `.venv` interpreter:

```powershell
if ($LASTEXITCODE -eq 0) {
    .\.venv\Scripts\python.exe .\evaluations\run_evaluations.py `
        --attach-browser-results .\evaluations\e2e\browser-results.json
} else {
    throw "Playwright E2E failed; see its output and browser-results.json."
}
```

### Recorded Stage 7 results

These are the existing recorded results, not a new run during documentation
preparation:

| Check | Result |
| --- | ---: |
| Evaluation scenarios | **32/32 passed** |
| Hard-constraint scenarios | **0/26 violations** |
| Latest full Python test suite (separate run) | **53 passed** |
| Playwright browser E2E | **1 passed** |
| Average MCP calls per scenario | **1.59** |
| Average scenario latency | **1.419 seconds** |
| Mock provider cost | **$0.00** (scripted responses, no billable model call) |
| Live LLM test | **NOT RUN** |
| Live restaurant-search verification | **PENDING** |
| Live provider usage and cost | **Unavailable; no confirmed live usage data** |

The evaluation lane used scripted model responses with real local backend and
MCP services and isolated temporary databases. It does not measure real-model
language understanding. The Stage 7 live LLM lane was not run because the
approved spend cap was $0. The 53-test full-suite result is from a separate,
later run; the Stage 7 scenario, constraint, latency, and cost metrics above
remain as recorded in the report. Live usage and cost are therefore
unavailable, **not a measured zero**. See the
[Stage 7 report](./evaluations/report.md) and
[machine-readable report](./evaluations/report.json) for scenario evidence.

## Screenshots

**Status: PENDING.** No genuine application screenshots have been captured.
Capture them from the running application before submission; do not use
mockups or generated images as evidence.

| Screen | Placeholder |
| --- | --- |
| Login and signup | **PENDING** — capture the actual running frontend. |
| Restaurant search and filters | **PENDING** — capture the actual running frontend. |
| Menu and cart | **PENDING** — capture the actual running frontend. |
| Order preview and history | **PENDING** — use a synthetic account and isolated database. |
| Genie chat | **PENDING** — label provider status accurately; do not imply live execution without evidence. |

## Walkthrough and submission checklist

- [Beginner-friendly 20-minute walkthrough](./docs/20-minute-walkthrough.md)
- [Final challenge requirement checklist](./docs/final-submission-checklist.md)

The checklist marks mocked-only, unverified, and remaining work separately; this
project is not presented as live-LLM-tested or production-hardened. Deployment
is not claimed as complete.

## Existing focused documentation

- [Dataset notes and ETA approximation](./twiggy_genie_v1/README.md)
- [MCP server configuration and deployment notes](./mcp_server/README.md)
- [Stage 7 evaluation procedure](./evaluations/README.md)
- [Detailed architecture and component relationships](./.github/modernize/assessment/engines/facts/architecture-diagram.md)
