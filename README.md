# Twiggy Genie

A demo food-ordering agent that works over MCP (Model Context Protocol). Built for India AI Open Round 2, AI Engineer (Build).

- **Live app:** https://twiggy-genie-fjpm.onrender.com/
- **MCP endpoint:** https://twiggy-genie-fjpm.onrender.com/mcp
- **API docs:** https://twiggy-genie-fjpm.onrender.com/docs
- **Design:** see [ARCHITECTURE.md](ARCHITECTURE.md)

The app runs on a free plan, so the first visit after a quiet period can take about a minute. Restaurants and dishes are sample data; no real food is ordered.

The changes in this working tree have not been pushed or redeployed yet. The live links may still serve an earlier revision; deploy this revision before using the hosted app for evaluation.

## Test login

| Email | Password | Profile |
|---|---|---|
| demo@example.com | TwiggyDemo123 | Bengaluru, vegetarian, peanut allergy, budget Rs 500 |

The chat uses the free Gemini tier. If it says the AI limit is used up, try again later. The MCP server does not call Gemini.

## Get a test token (for MCP)

```powershell
$body = '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
Invoke-RestMethod -Method Post -Uri https://twiggy-genie-fjpm.onrender.com/api/eval/token -ContentType "application/json" -Body $body
```

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`
- `allergens`: `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`
- `city`: `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`
- Optional `delivery_lat` and `delivery_lng` make ETA use the delivery point instead of the city-centre fallback. The web app can request the browser's location after explicit user consent; coordinates are saved with the profile and do not replace the street address.

In MCP Inspector, choose **Streamable HTTP**, enter the MCP endpoint and add the header `Authorization: Bearer YOUR_TOKEN`.

**Tools:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`, `get_favorites`

## Safety rules (in code)

- Dishes that break the user's diet or contain their allergen cannot be added.
- Restaurants marked closed or outside their opening hours, and restaurants in other cities, cannot take orders.
- `place_order` needs a confirmation id from `preview_order`. It is tied to one user and cart, expires after 5 minutes and works once.
- The built-in agent never gives `place_order` to the AI model. Python calls it only after the user types "yes".
- Explicit total limits are checked in `preview_order`. Orders above Rs 2000 or the user's usual budget require a second confirmation.
- Bearer tokens expire after 30 days. Profile changes are available in the Profile dialog.
- Restaurant descriptions are not exposed by the MCP tools; those fields contain untrusted dataset text.

## Feature status

| Item | Status |
|---|---|
| M1 Auth and profile | Done (sign-up/login, name and email, editable preferences, address, and optional delivery coordinates) |
| M2 Commerce API | Done |
| M3 MCP server | Done: typed tools, per-user auth, expiring confirmations |
| M4 Genie agent | Done: quantity and edit handling, previews, confirmation gates |
| M5 Guardrails | Done: server-side diet, allergen, open-hours, total-limit and budget checks |
| M6 Evals | 40-intent runner and grader; current post-hardening metrics are pending a Gemini API key |
| G1 Streaming and tool trace | Streaming replies, readable tool names/inputs, and running/completed/failed status |
| G2 Preference memory | Past orders power the `get_favorites` tool |
| G3 Live order tracking in chat | A live order card updates its progress timeline until terminal status |
| Bonus features | Hinglish requests and replies |

### UI screenshot checklist

| Requirement | Screenshot evidence |
|---|---|
| Chatbot response | Genie reply bubble after the request |
| Readable tool name | Expanded tool card title, such as “Search Restaurants” |
| Tool input parameters | JSON inputs inside the expanded tool card |
| Streaming response | Capture while reply text is appearing, before completion |
| Tool execution status | Card changes from Running to Completed or Failed |

## Assumptions

- Delivery time = preparation time + 3 minutes per km using haversine distance from the saved delivery coordinates. If no coordinates are shared, the city centre is used.
- Order status is simulated by time: accepted at 30 s, preparing at 60 s, out for delivery at 120 s, delivered at 180 s.
- Opening hours are enforced in India Standard Time; `is_open: false` always blocks ordering.

## Run it locally (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version   # must be Python 3.10 or newer
pip install -r requirements.txt
python seed.py
copy .env.example .env    # then add your Gemini key
python -m uvicorn main:app
```

Open http://127.0.0.1:8000. For the terminal agent, run `python genie.py` in a second terminal.

## Deployment (Render)

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Key for the Gemini API |
| `DATABASE_URL` | Postgres connection string (SQLite if unset) |
| `PORT` | Set by the host |

Build: `pip install -r requirements.txt`  
Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`

Built with Python 3.11+, FastAPI, the MCP Python SDK, SQLAlchemy, Neon Postgres, Gemini (`gemini-3.5-flash-lite`) and one HTML page.

## Evals

With the local server running:

```powershell
python run_evals.py --limit 40   # all 40 sample intents; starts a fresh run
python run_evals.py --limit 25 --pause 0
python run_evals.py --limit 40 --resume  # explicitly reuse successful current-version results
python evals.py       # 4 targeted checks
```

The runner checks that any simulated choice was actually shown and matches the intent, verifies the ordered items/quantity/total and confirmation sequence, and records task success, violations, tool calls, latency and estimated token cost. It runs from a clean slate unless `--resume` is supplied. `EVAL_RESULTS.md` is written by the latest run. The previously committed 30-intent numbers are a pre-hardening baseline and are not current results; a post-change Gemini run is required before reporting a pass rate.

The app and tests require Python 3.10+. Render is pinned to Python 3.11 in `runtime.txt`.

## AI usage log

| Date | AI help (Claude) | My work |
|---|---|---|
| 22 Dec | Wrote code for the database, auth, search, cart, orders, MCP server, agent and web page; explained errors | Set up the project, added the files, ran and tested them |
| 23 Dec | Wrote the eval script and fixes, drafted the documents; helped with deployment | Deployed to Render and Neon, tested the live MCP server, ran the evals |