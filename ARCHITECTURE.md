# Twiggy Genie: Architecture

## Diagram

```mermaid
flowchart LR
  B[Browser: index.html] -->|POST /genie/chat| W[web.py]
  W --> G[genie.py: agent loop]
  G <-->|function calling| L[Gemini]
  G -->|MCP, bearer token| M[/mcp: mcp_server.py/]
  X[Other MCP clients] -->|MCP, bearer token| M
  R[REST clients] --> A[REST /api]
  M --> C[search, menu, cart, orders]
  A --> C
  C --> D[(Postgres on Neon / SQLite locally)]
```

One FastAPI app (main.py) serves the page, the REST API and the MCP server.
Genie uses the same MCP tools as any outside client, and both MCP and REST
call the same functions, so the rules live in one place.

## Ordering flow

1. Search returns only open restaurants in the user's city, and dishes that fit their diet and allergies.
2. `add_to_cart` checks city, open status, diet, allergens and one restaurant per cart.
3. `preview_order` checks again and stores a confirmation id (5 minutes) with the items and total.
4. The user says yes.
5. `place_order` needs that id: same user, unused, not expired, cart unchanged.

## Data model

| Table | Holds |
|---|---|
| restaurants, dishes | The given dataset, with its ids |
| users | Email, password hash, diet, allergens, city, address, budget |
| tokens | Hash of each bearer token and its user |
| cart_items | User, dish, quantity |
| confirmations | Id, user, previewed items, total, expiry, used flag |
| orders | User, items, total, time placed, cancelled flag |

## Guardrails in code

- Diet and allergen filter on search, menu and cart.
- Genie is never given `place_order`; only the code calls it, after a "yes".
- Genie can add only a dish whose name the user typed or was shown.
- Orders above Rs 2,000 need a second confirmation in Genie.
- Restaurant descriptions are never returned by any tool, so injected text does not reach the model.

## Trade-offs and limits

- A confirmation id proves a preview happened, not that a human agreed. External MCP clients must ask the user themselves, and can set `confirm_large_order` themselves.
- The add-to-cart check matches dish names in the conversation. It cannot tell which restaurant the user meant when names repeat.
- ETA is preparation time plus 3 minutes per km from the city centre, not from the address.
- Only `is_open` closes a restaurant. Set `ENFORCE_HOURS=1` to check opening hours too.
- Order status is calculated from elapsed time (a fast demo simulator).
- Chat memory is kept in server memory and resets on restart.
- Tokens do not expire.
- The free Gemini quota limits how many chats and evals can run per day.
- Search returns at most 10 restaurants with 5 dishes each.