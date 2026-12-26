# Architecture Diagram

Twiggy Genie is a browser-based food-ordering application with a FastAPI
backend, SQLite persistence, an MCP tool server, and an optional external LLM
provider. The diagrams show the existing local integration; live provider
behavior was not tested.

## Application Architecture

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart TD
    subgraph ClientLayer["Client layer"]
        Browser["Frontend HTML CSS JavaScript"]
    end
    subgraph ServiceLayer["Application services"]
        Backend["FastAPI backend"]
        Genie["AI Genie agent"]
        MCP["Streamable HTTP MCP server"]
        Provider["OpenAI Responses API"]
    end
    subgraph DataLayer["Data"]
        SQLite[("SQLite users tokens orders")]
        Dataset["Restaurant and dish JSON files"]
        Memory["In-memory carts and confirmations"]
    end

    Browser -->|"REST requests and chat"| Backend
    Backend -->|"agent chat route"| Genie
    Genie -->|"model request"| Provider
    Genie -->|"tool calls with bearer header"| MCP
    MCP -->|"authenticated REST calls"| Backend
    Backend -->|"users tokens and saved orders"| SQLite
    Backend -->|"restaurant and menu reads"| Dataset
    Backend -->|"cart and preview state"| Memory
```

### Technology Stack Summary

| Layer | Technology | Version | Purpose |
| --- | --- | --- | --- |
| Client | HTML, CSS, browser JavaScript | Browser-native | Authentication, restaurant discovery, cart, orders, and chat UI |
| API | Python | 3.12 local verification | Backend runtime |
| API | FastAPI | 0.168.4 | REST endpoints and request handling |
| API | Pydantic | 2.14.4 | Request and response data validation |
| ASGI | Uvicorn | 0.58.0 | Local backend and MCP HTTP serving |
| Persistence | SQLite | Python standard library | User profiles, token records, and permanent orders |
| Tool protocol | MCP Python SDK | 1.30.0 | Streamable HTTP tool server and client |
| HTTP client | HTTPX | 0.29.0 | MCP-to-backend API requests |
| LLM integration | OpenAI Python SDK | 3.76.1 | Optional Responses API integration |
| Tests | pytest | 8.4.2 | Python test suite |
| Browser tests | Playwright | 1.55.0 | Frontend browser E2E |

Versions are taken from the pinned dependency manifests, except Python and
Playwright which describe the local verification environment.

### Data Storage & External Services

The application loads restaurant and dish records from the supplied JSON
dataset. SQLite stores user accounts, token hashes with expiry/revocation
metadata, and saved orders. Cart contents and temporary checkout confirmations
are in process memory and do not survive a backend restart. The Genie agent can
call the OpenAI Responses API when a key is configured, then invoke tools over
MCP; no real model request was executed during the recorded evaluation.

### Key Architectural Decisions

- The backend remains the authorization and validation boundary for ownership,
  food-safety preferences, budget, restaurant availability, and orders.
- MCP tools use the authenticated HTTP bearer-token context and proxy to the
  backend API rather than reading the dataset for restaurant search or menus.
- Order state persists in SQLite; cart and preview-confirmation state is
  intentionally transient in the current implementation.

## Component Relationships

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart LR
    subgraph cPresentation["Presentation"]
        cBrowser["Browser frontend"]
    end
    subgraph cBackendLayer["Backend application"]
        cFastAPI["FastAPI application"]
        cRestaurant["Restaurant routes"]
        cAuth["Authentication routes"]
        cCart["Cart routes"]
        cOrders["Order routes"]
        cGenieRoute["Agent chat route"]
        cGenie["Genie orchestration"]
    end
    subgraph cMcpLayer["MCP integration"]
        cMCP["MCP tools and HTTP server"]
    end
    subgraph cDataLayer["Data access"]
        cSQLite[("SQLite database")]
        cJSON["Restaurant and dish JSON"]
        cMemory["In-memory cart and confirmations"]
    end
    subgraph cCrossLayer["Cross-cutting security"]
        cBearer["Bearer token and ownership checks"]
    end

    cBrowser -->|"REST and chat requests"| cFastAPI
    cFastAPI -->|"routes requests to"| cRestaurant
    cFastAPI -->|"routes requests to"| cAuth
    cFastAPI -->|"routes requests to"| cCart
    cFastAPI -->|"routes requests to"| cOrders
    cFastAPI -->|"routes requests to"| cGenieRoute
    cGenieRoute -->|"dispatches chat"| cGenie
    cGenie -->|"calls authenticated tools"| cMCP
    cMCP -->|"calls backend REST API"| cFastAPI
    cRestaurant -->|"reads records"| cJSON
    cRestaurant -->|"reads profile budget"| cSQLite
    cAuth -->|"reads and writes users and tokens"| cSQLite
    cCart -->|"reads preferences"| cSQLite
    cCart -->|"reads and updates cart"| cMemory
    cOrders -->|"reads and writes orders"| cSQLite
    cOrders -->|"reads menu and restaurant data"| cJSON
    cOrders -->|"uses cart and confirmation state"| cMemory
    cBearer -.->|"protects private routes"| cAuth
    cBearer -.->|"protects private routes"| cCart
    cBearer -.->|"protects private routes"| cOrders
    cBearer -.->|"validates MCP requests"| cMCP
```

### Component Inventory

| Component | Layer | Type | Responsibility |
| --- | --- | --- | --- |
| `frontend/index.html`, `script.js`, `style.css` | Presentation | Browser UI | Login/signup, restaurant search, profile, cart, checkout, order history/tracking/cancellation, and Genie chat |
| `backend/main.py` | API | FastAPI application and restaurant routes | Health, restaurant search, details, menus, ETA, and router registration |
| `backend/auth.py` | Security and persistence | Authentication router and SQLite access | Signup/login/logout, profile, token expiry/revocation, and database connection lifecycle |
| `backend/cart.py` | Business logic | Cart router | User-specific cart operations and diet/allergen checks |
| `backend/orders.py` | Business logic | Order router | Preview, confirmation, persistent orders, ownership, lifecycle, and cancellation |
| `backend/genie.py` | API | Agent chat route | Authenticated entry point for Genie conversations and confirmation actions |
| `backend/genie_agent.py` | Business logic | Agent orchestration | Conversation state, model requests, MCP client calls, and safety instructions |
| `mcp_server/server.py` | Integration | Streamable HTTP MCP server | Bearer validation and structured proxy calls to backend APIs |
| `twiggy_genie_v1/*.json` | Data | Supplied dataset | Restaurant, menu, and sample-intent data |
| SQLite database | Data | Relational persistence | User and token records plus saved order history |
| In-memory maps | Data | Process-local state | Temporary carts and checkout confirmations |
