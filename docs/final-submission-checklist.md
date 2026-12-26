# Twiggy Genie Final Challenge Checklist

This checklist distinguishes implementation from verified behavior. It
reflects the current project and recorded Stage 7 evidence; it is not a claim
that every hackathon requirement has been independently re-tested for this
document.

Status meanings:

- **Verified**: supported by recorded local tests or direct implementation
  evidence.
- **Implemented; limited verification**: the feature exists, but the recorded
  evidence does not establish every requested scenario.
- **Mocked only**: the integration was exercised with a scripted provider, not
  a real LLM.
- **Not performed**: no actual live-provider validation or artifact exists.
- **Action required**: complete before claiming production or submission
  readiness.

## Application requirements

| Requirement | Status | Evidence or remaining action |
| --- | --- | --- |
| Signup, login, logout, password hashing, token expiry and revocation | Verified | `tests/test_security_foundation.py`; Stage 7 auth scenarios and browser session test |
| User profile with city, address, diet, allergens, and budget | Verified | Backend profile routes; Playwright flow saves a synthetic profile |
| Private cart and order ownership | Verified | Stage 7 missing/expired/revoked token and cross-user scenarios |
| Dataset usage and original IDs | Implemented; limited verification | Dataset notes in [`twiggy_genie_v1/README.md`](../twiggy_genie_v1/README.md); JSON counts are 120 restaurants, 3,000 dishes, and 40 sample intents |
| Restaurant search, menu access, filters, and ETA approximation | Implemented; limited verification | Routes in `backend/main.py`; Stage 7 covered closed-restaurant behavior and description omission, not every filter combination |
| Food preference and allergen enforcement | Verified for recorded scenarios | Stage 7 vegetarian, Jain, eggetarian, allergen, and checkout revalidation scenarios |
| Budget enforcement, high-value confirmation, and closed-restaurant checkout block | Verified for recorded scenarios | Stage 7 hard-budget, high-value confirmation, and closed-restaurant scenarios |
| Order preview and explicit user confirmation | Verified for recorded scenarios | Stage 7 explicit-confirmation scenarios and browser checkout |
| Persistent order history, owner-only tracking, cancellation rules, and sequential lifecycle | Verified for recorded scenarios | Stage 7 lifecycle, tracking, cancellation, cross-user, and browser order-action tests |
| Eight core MCP tools and bearer-token request identity | Implemented; locally exercised | [`mcp_server/README.md`](../mcp_server/README.md); real local MCP client/services were used in the Stage 7 lane |
| Additional cart quantity update and removal tools | Implemented | `update_cart_quantity` and `remove_from_cart` are additional tools beyond the eight core tools |
| Genie natural-language orchestration and multi-turn flow | Mocked only | Stage 7 scripted provider exercised local backend/MCP orchestration; this does not establish real-model language understanding |
| Frontend signup, search/menu/cart, checkout, order history, cancel, track, and revoked-session handling | Verified in one browser E2E flow | Playwright: 1 passed; see [`evaluations/e2e/browser-results.json`](../evaluations/e2e/browser-results.json) |
| Frontend live Genie response | Not performed | E2E confirmed the provider-unavailable message; no real provider call occurred |

## Stage 7 evaluation evidence

The preserved report at [`evaluations/report.md`](../evaluations/report.md)
records:

| Metric | Recorded result |
| --- | ---: |
| Evaluation scenarios passed | **32/32** |
| Hard-constraint violations | **0/26** |
| Python tests passed | **25** |
| Playwright tests passed | **1** |
| Average MCP tool calls | **1.59** |
| Average scenario latency | **1.419 seconds** |
| Scripted-provider cost | **$0.00** |
| Live LLM status | **NOT_RUN** |
| Live provider usage/cost | **Unavailable** |

The Stage 7 lane used scripted responses, real local backend/MCP services, and
isolated temporary SQLite databases with synthetic users. Live LLM testing was
not performed because `OPENAI_API_KEY` is not configured. The approved spend
cap was $0; no real API request was made. Live cost is unavailable, not a
measured zero. See [`evaluations/README.md`](../evaluations/README.md) for
reproducible commands and metric definitions.

## Security and operational readiness

| Item | Status | Action |
| --- | --- | --- |
| Bearer tokens kept out of ordinary MCP tool arguments | Verified | MCP authenticates the HTTP request header |
| Backend validates owner, food-safety, budget, and order rules | Verified for recorded scenarios | Preserve backend as the authorization/validation boundary |
| Restaurant data treated as untrusted instructions | Verified for recorded scenario | Continue excluding descriptions from search results and treating tool data as untrusted |
| `OPENAI_API_KEY` and other secrets protected | Action required before live provider use | Configure using a local secret store or process environment; never commit or log credentials |
| CORS restricted for public hosting | Implemented; deployment config required | Exact origins are configured with `TWIGGY_CORS_ALLOWED_ORIGINS`; defaults allow only local frontend origins |
| Evaluation-token route restricted | Implemented | `/api/eval/token` returns 404 unless `TWIGGY_EVAL_TOKEN` is set, then requires `X-Eval-Token`; keep unset publicly |
| MCP protected for remote deployment | Implemented; deployment config required | Loopback HTTP only by default; non-loopback binds require TLS cert/key, and remote plaintext HTTP is rejected |
| Project ignore rules checked | Action required | No project-root `.gitignore` was found in the audit; prevent committing DB files, virtual environments, tokens, or keys |
| Database/cart operational expectations documented | Verified | Orders persist in SQLite; carts and checkout confirmations are in memory and are lost on backend restart |

## Submission assets and final actions

- [ ] Configure a permitted LLM provider key securely if live Genie behavior is
  required; then make a real request and report the actual result and usage.
- [ ] Capture real screenshots from the running application and replace the
  placeholders in [`README.md`](../README.md).
- [ ] Review the README setup commands on a clean Windows environment.
- [ ] Set deployment-specific CORS origins and TLS/network settings; keep the
  evaluation helper disabled and add project ignore rules before public
  deployment.
- [ ] Run the Python, evaluation, and Playwright commands and preserve the
  resulting actual reports. Do not present scripted-provider results as live
  LLM results.
- [ ] Rehearse the [20-minute walkthrough](./20-minute-walkthrough.md) with a
  synthetic user and an isolated demo database.

## Overall status

The project has recorded local backend/MCP evaluations and a browser E2E pass,
with no hard-constraint violations in the 26 constrained evaluation cases.
The current evidence supports a local walkthrough using the scripted-provider
results. It does **not** establish live LLM quality or public-production
readiness.
