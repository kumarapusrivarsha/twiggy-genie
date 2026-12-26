# Twiggy Genie: Architecture

## Diagram

```mermaid
flowchart LR
  B[Browser: index.html] -->|POST /genie/chat| W[web.py]
  W --> G[genie.py: agent loop]
  G <-->|function calling| L[Gemini]
  G -->|MCP, expiring bearer token| M[/mcp: mcp_server.py/]
  X[Other MCP clients] -->|MCP, bearer token| M
  R[REST clients] --> A[REST /api]
  M --> C[search, menu, cart, orders]
  A --> C
  C --> D[(Postgres on Neon / SQLite locally)]
  W -->|profile, streamed order status| B
```

One FastAPI app (main.py) serves the page, the REST API and the MCP server.
Genie uses the same MCP tools as any outside client, and both MCP and REST
call the same functions, so the rules live in one place.

## Ordering flow

1. Search returns only restaurants open now in the user's city, and dishes that fit their diet and allergies.
2. `add_to_cart` checks city, open status, diet, allergens and one restaurant per cart.
3. `preview_order` checks again, enforces an explicit total limit, and stores a confirmation id (5 minutes) with the items and total.
4. The user sees the bill and confirms; an order above the usual budget or Rs 2,000 asks for one additional confirmation.
5. `place_order` needs that id: same user, unused, not expired, cart unchanged, and the required confirmation flags.
6. `get_favorites` derives the user's usual dishes from recent orders, then filters them against today's diet, allergies, city and restaurant hours.

## Data model

| Table | Holds |
|---|---|
| restaurants, dishes | The given dataset, with its ids |
| users | Email, password hash, diet, allergens, city, address, budget and optional delivery coordinates |
| tokens | Hash of each 30-day bearer token and its user |
| cart_items | User, dish, quantity |
| confirmations | Id, user, previewed items, total, expiry, used flag |
| orders | User, items, total, time placed, cancelled flag |

## Guardrails in code

- Diet and allergen filter on search, menu and cart.
- Genie is never given `place_order`; only the code calls it, after a "yes".
- Quantity and explicit total limits are parsed and applied in code; preview/order endpoints enforce them again.
- Genie can add only a dish whose name the user typed or was shown.
- Orders above Rs 2,000 or the user's default budget need a second confirmation in Genie and at the commerce API.
- Restaurant descriptions are never returned by any tool, so injected text does not reach the model.
- Restaurant opening hours are always enforced in IST.

## Trade-offs and limits

- A confirmation id proves a preview happened, not that a human agreed. External MCP clients must ask the user themselves, and can set `confirm_large_order` themselves.
- The add-to-cart check matches dish names in the conversation. It cannot tell which restaurant the user meant when names repeat.
- ETA is preparation time plus 3 minutes per km using haversine distance from saved delivery coordinates. The city centre is a fallback when a user does not share coordinates.
- Order status is calculated from elapsed time (a fast demo simulator).
- Chat session state is kept in server memory and resets on restart. Preference memory comes from persisted orders.
- `/genie/order-events` streams status changes as authenticated Server-Sent Events and ends when the order reaches a terminal status.
- Tokens expire after 30 days.
- The free Gemini quota limits how many chats and evals can run per day.
- Search returns at most 10 restaurants with 5 dishes each.