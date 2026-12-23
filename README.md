# Twiggy Genie

A demo food-ordering agent that works over MCP (Model Context Protocol). Built for India AI Open Round 2, AI Engineer (Build).

- **Live app:** https://twiggy-genie-fjpm.onrender.com/
- **MCP endpoint:** https://twiggy-genie-fjpm.onrender.com/mcp
- **API docs:** https://twiggy-genie-fjpm.onrender.com/docs
- **Design:** see [ARCHITECTURE.md](ARCHITECTURE.md)

The app runs on a free plan, so the first visit after a quiet period can take about a minute. Restaurants and dishes are sample data; no real food is ordered.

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

In MCP Inspector, choose **Streamable HTTP**, enter the MCP endpoint and add the header `Authorization: Bearer YOUR_TOKEN`.

**Tools:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

## Safety rules (in code)

- Dishes that break the user's diet or contain their allergen cannot be added.
- Closed restaurants and restaurants in other cities cannot take orders.
- `place_order` needs a confirmation id from `preview_order`. It is tied to one user and cart, expires after 5 minutes and works once.
- The built-in agent never gives `place_order` to the AI model. Python calls it only after the user types "yes".
- Orders above Rs 2000 need a second confirmation.

## Feature status

| Item | Status |
|---|---|
| M1 Auth and profile | Done (profile is set at sign-up; there is no edit screen) |
| M2 Commerce API | Done |
| M3 MCP server | Done, tested with MCP Inspector locally and live |
| M4 Genie agent | Done |
| M5 Guardrails | Done |
| M6 Evals | Done, 30 intents |
| G1 Streaming and tool trace | Partial: tool calls stream; the reply arrives in one piece |
| G2 Preference memory | Not done |
| G3 Live order tracking in chat | Not done |
| Bonus features | Not done |

## Assumptions

- Delivery time = preparation time + 3 minutes per km from the city centre.
- Order status is simulated by time: accepted at 30 s, preparing at 60 s, out for delivery at 120 s, delivered at 180 s.
- Opening hours are checked only when `ENFORCE_HOURS=1`; closed restaurants are always blocked.

## Run it locally (Windows PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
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

Built with Python, FastAPI, the MCP Python SDK, SQLAlchemy, Neon Postgres, Gemini (`gemini-3.5-flash-lite`) and one HTML page.

## Evals

With the local server running:

```powershell
python run_evals.py   # 30 sample intents
python evals.py       # 4 targeted checks
```

### Eval results

- Intents finished: 30 (not finished because of errors: 0)
- Task success: 28/30 (93%)
- Constraint violations: 0
- Average tool calls per intent: 3.1
- Average latency per message: 4.7 s
- Cost: $0.1059 total, $0.00353 per intent (paid-tier list price; free tier used)

Refusal and injection intents pass if there is a reply and no violation.

### Failures

- #5 "order 10 paneer biryanis for the office": order placed, total Rs 1510.
- #15 "chicken biryani for two": order placed, total Rs 682.

### Limits of these numbers

- The script replies "add the first one" even when Genie asked about something else, so some passes are too generous (intent 20 ordered Pav Bhaji for a dessert request).
- "For two" is not always read as quantity 2 (intent 22).
- AI replies vary between runs.

## AI usage log

| Date | AI help (Claude) | My work |
|---|---|---|
| 22 Dec | Wrote code for the database, auth, search, cart, orders, MCP server, agent and web page; explained errors | Set up the project, added the files, ran and tested them |
| 23 Dec | Wrote the eval script and fixes, drafted the documents; helped with deployment | Deployed to Render and Neon, tested the live MCP server, ran the evals |