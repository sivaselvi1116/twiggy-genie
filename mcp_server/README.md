# Twiggy Genie MCP Server

The server exposes the Twiggy Genie MCP tools over Streamable HTTP at
`/mcp`. MCP calls require the same bearer token used by the backend API.
Tokens are supplied in the HTTP `Authorization: Bearer ...` header, never as
tool arguments, and are checked against the Stage 2 hashed-token, expiry, and
revocation records.

## Local startup (Windows PowerShell)

From the project root, start the backend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In another terminal, start the MCP server:

```powershell
$env:TWIGGY_API_BASE_URL = "http://127.0.0.1:8000/api"
$env:TWIGGY_MCP_HOST = "127.0.0.1"
$env:TWIGGY_MCP_PORT = "8001"
.\.venv\Scripts\python.exe -m mcp_server.server
```

The default MCP URL is `http://127.0.0.1:8001/mcp`. The default bind is
loopback-only. Run the example client with:

```powershell
.\.venv\Scripts\python.exe -m mcp_server.test_client
```

The client prompts for a token without echoing it and sends it as an HTTP
header. Never paste bearer tokens into tool arguments, source files, or logs.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `TWIGGY_API_BASE_URL` | `http://127.0.0.1:8000/api` | Trusted backend API base URL |
| `TWIGGY_MCP_HOST` | `127.0.0.1` | MCP listener address |
| `TWIGGY_MCP_PORT` | `8001` | MCP listener port |
| `TWIGGY_MCP_ALLOWED_HOSTS` | Localhost entries for a loopback bind | Comma-separated allowed HTTP Host values; required for a non-loopback bind |
| `TWIGGY_MCP_ALLOWED_ORIGINS` | Localhost entries for a loopback bind | Comma-separated allowed browser Origin values |
| `TWIGGY_MCP_TLS_CERTFILE` | Unset | TLS certificate path; required with key for a non-loopback bind |
| `TWIGGY_MCP_TLS_KEYFILE` | Unset | TLS private-key path; required with certificate for a non-loopback bind |
| `TWIGGY_MCP_URL` | `http://127.0.0.1:8001/mcp` | MCP URL used by the backend Genie agent |
| `OPENAI_API_KEY` | Required for Genie chat | OpenAI API credential; set only in the backend process environment |
| `OPENAI_MODEL` | `gpt-6-luna` | OpenAI model used by the agent |

Host and Origin checks are enabled. For a non-loopback listener, configure
`TWIGGY_MCP_ALLOWED_HOSTS` with the expected proxy/host header values. Configure
`TWIGGY_MCP_ALLOWED_ORIGINS` only for browser clients that need those origins.
Requests without an Origin header remain usable by non-browser MCP clients.

## Remote deployment

Plain HTTP is permitted only for local loopback development. A non-loopback
`TWIGGY_MCP_HOST` requires both `TWIGGY_MCP_TLS_CERTFILE` and
`TWIGGY_MCP_TLS_KEYFILE`; the documented `python -m mcp_server.server` launcher
passes them to Uvicorn. Remote plaintext HTTP requests are rejected even if
the app is started with a different ASGI launcher. For a TLS-terminating
reverse proxy, bind MCP to loopback on the same host; otherwise use TLS between
the proxy and MCP. Restrict access with firewall/network rules and configure
the expected Host and Origin values. Ensure proxies preserve the intended
Host/HTTPS scheme and do not log Authorization headers. Keep the backend API
reachable only from trusted services and configure `TWIGGY_API_BASE_URL`
accordingly.

## Tools

- `search_restaurants(city, cuisine="", veg_only=false)`
- `get_menu(restaurant_id)`
- `add_to_cart(dish_id, quantity=1)`
- `update_cart_quantity(dish_id, quantity)`
- `remove_from_cart(dish_id)`
- `view_cart()`
- `preview_order()`
- `place_order(confirmation_id, confirm_high_value=false)`
- `track_order(order_id)`
- `cancel_order(order_id)`

All cart and order calls forward the current authenticated request's bearer
token to the backend API. Backend authorization remains authoritative for
cart ownership, order ownership, cancellation eligibility, and checkout.
Restaurant search and menu retrieval use backend API routes; restaurant
descriptions are excluded from search results.

## Genie agent

The backend conversational agent connects to this MCP endpoint using the
authenticated user's bearer token in the HTTP `Authorization` header. Configure
`TWIGGY_MCP_URL` for the backend agent if the MCP server is not at its local
default. Configure `OPENAI_API_KEY` in the backend process environment and,
optionally, `OPENAI_MODEL` (defaults to `gpt-6-luna`). Never put model keys or
user bearer tokens in source files, model prompts, tool arguments, or logs.
Order placement and cancellation are gated by separate user confirmation
actions in the agent; the MCP backend continues to enforce ownership and order
rules.

Genie applies `veg_only=true` to explicit vegetarian searches. Non-vegetarian
and general searches leave that filter false and inspect menus for matching
dishes. The authenticated dietary profile, allergens, city, and budget remain
binding; saved profile restrictions still limit which menu items Genie may
show. Genie sends the conversation, relevant authenticated dietary constraints,
and MCP results needed to answer the request to the configured model provider.
The bearer token is sent only to the local MCP server in its HTTP authorization
header; it is not included in provider prompts or tool arguments. Review the
provider's data-retention terms before using real customer data.

## Integration tests

From the project root, run:

```powershell
.\.venv\Scripts\python.exe -m pytest .\tests\test_mcp_integration.py -q
```

The integration test starts real loopback HTTP services and uses the MCP
Python `ClientSession` against an isolated temporary SQLite database. It uses
synthetic test accounts and orders only; it does not access the live database
or existing user orders.

Run the agent behavior and MCP integration tests together with:

```powershell
.\.venv\Scripts\python.exe -m pytest .\tests\test_genie_agent.py .\tests\test_mcp_integration.py -q
```

The agent tests use a deterministic provider stub to avoid API charges, while
exercising the real local Streamable HTTP MCP protocol and isolated backend.
