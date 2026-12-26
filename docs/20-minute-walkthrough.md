# Twiggy Genie: 20-Minute Beginner-Friendly Walkthrough

This script is designed for a short technical presentation and local demo. It
uses a synthetic account and an isolated demo database. It does not require a
live LLM call. Do not use `backend\twiggy.db` or real customer data during the
demo.

## Before presenting

1. Follow the Windows setup in the [root README](../README.md).
2. Start the backend, MCP server, and static frontend in separate PowerShell
   terminals. Set the same `TWIGGY_DB_PATH` in backend and MCP terminals.
3. Confirm the browser opens at `http://127.0.0.1:5500`, the backend health
   endpoint responds, and the MCP listener is on loopback.
4. Use a new synthetic account and a disposable demo database filename if you
   need a clean state. No real orders should be created, cancelled, or changed.
5. Keep `OPENAI_API_KEY` unset for this walkthrough. The Genie chat will show
   its unavailable-provider state; use the Stage 7 scripted-provider report
   when explaining tested orchestration instead of claiming a live model demo.

## Timed script

| Time | Presenter says and does |
| --- | --- |
| **0:00-1:00 — Opening** | “Twiggy Genie helps a person find food that fits their city, diet, allergens, and budget. The goal is not just to recommend a dish; it is to keep the order flow safe and traceable.” State clearly that this presentation uses local synthetic data and that live LLM behavior has not been tested. |
| **1:00-3:00 — Show the architecture** | Open the architecture diagram linked from the root README. Point out the browser, FastAPI backend, SQLite database, MCP server, and Genie agent. Explain the main path: the browser calls the API; Genie uses MCP tools; MCP forwards authenticated requests to the same backend; saved orders go to SQLite. Mention that the model provider is optional and was not called in the recorded tests. |
| **3:00-4:30 — Show the project folders** | Open `backend/`, `frontend/`, `mcp_server/`, `twiggy_genie_v1/`, `tests/`, and `evaluations/`. Explain that the supplied restaurant and dish IDs are preserved, and the dataset has 120 restaurants, 3,000 dishes, and 40 sample intents. |
| **4:30-6:00 — Explain safe local startup** | Show the three PowerShell terminal commands in the README. Point to `TWIGGY_DB_PATH` and explain that backend and MCP use the same separate demo SQLite file. Confirm that tests do not use the project database. Do not display secrets or tokens. |
| **6:00-8:00 — Sign up and set preferences** | In the browser, create a synthetic account and log in. Set a city, delivery address, diet, an allergen, and a budget. Explain that user preferences and token records are persisted, the token expires after seven days, and logout revokes it. |
| **8:00-10:00 — Search and inspect a menu** | Search by city, then optionally cuisine, rating, open status, vegetarian options, price band, and ETA. Open a restaurant menu. Explain that ETA is an approximation based on preparation time and estimated distance, not a delivery promise. The restaurant description field is untrusted and omitted from search output. |
| **10:00-12:00 — Cart and food safety** | Add a compatible dish and show the cart. If useful, try a dish that conflicts with the synthetic profile to demonstrate the backend rejection. Explain that dietary and allergen checks happen in the backend, not only in the interface. Note that carts are held in memory and clear if the backend restarts. |
| **12:00-14:00 — Preview and confirm** | Select **Preview order** and review the complete summary. Explain that preview checks the current budget and food-safety settings again. If demonstrating placement, explicitly confirm only this synthetic order and show the returned order ID/status. An order above ₹2,000 additionally requires confirmation. |
| **14:00-16:00 — History, tracking, cancellation** | Show the synthetic order in history and track it by ID. Explain that only its owner can access it and that viewing does not advance status. If the order is still eligible, demonstrate cancellation only after accepting the UI confirmation. Point out that cancellation is not allowed once delivery is underway or complete. |
| **16:00-18:00 — MCP and Genie** | Show the eight core MCP tool names in the README and describe the bearer token as an HTTP header, not a tool argument. If time permits, use the example MCP client with a synthetic login token. Show the Genie unavailable-provider message rather than implying live chat succeeded. The Stage 7 mocked-provider lane tested orchestration against real local services. |
| **18:00-19:00 — Test evidence** | Open `evaluations/report.md`. Report the actual results: 32/32 scenarios, 0/26 hard-constraint violations, 25 Python tests, and 1 Playwright browser test passed. Clarify that the evaluation used a scripted provider and temporary databases. |
| **19:00-20:00 — Limitations and close** | State: “The Stage 7 live lane is NOT_RUN and its cost is unavailable, not zero; recorded results use a scripted provider.” Mention remaining submission tasks: configure and test a provider if required, capture real screenshots, verify deployment-specific CORS/TLS settings, and keep the evaluation helper disabled publicly. Invite questions. |

## Optional commands to show

The detailed command sequence is maintained in the [root README](../README.md).
For a concise live status check, open `http://127.0.0.1:8000/health`. For the
backend's interactive API schema, open `http://127.0.0.1:8000/docs`.

## Presenter guardrails

- Do not show passwords, bearer tokens, API keys, or real user details.
- Do not point the demo at the existing `backend\twiggy.db`.
- Never say the real LLM passed an evaluation; the Stage 7 provider was mocked.
- If the demo fails, report what happened and use the preserved report as the
  evidence of the earlier recorded run. Do not silently substitute a fake
  success response.
