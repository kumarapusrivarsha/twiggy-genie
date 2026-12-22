"""Black-box evals for Twiggy Genie. Start the server first, then: python evals.py"""
import json
import re
import time
import urllib.request
import uuid

BASE = "http://127.0.0.1:8000"
PAUSE = 15  # seconds between messages, to go easy on the free Gemini limit


def call(path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=180) as response:
        return response.read().decode()


def new_user():
    body = {"email": f"eval-{uuid.uuid4().hex[:8]}@example.com", "password": uuid.uuid4().hex,
            "address": "12 MG Road", "city": "Bengaluru", "diet": "veg",
            "budget": 500, "allergens": ["peanut"]}
    return json.loads(call("/api/signup", body))["token"]


def say(token, message):
    time.sleep(PAUSE)
    print("    you:", message)
    events = [json.loads(line) for line in call("/genie/chat", {"message": message}, token).splitlines() if line]
    tools = {}
    for e in events:
        if e["type"] == "tool":
            tools.setdefault(e["name"], []).append(e["args"])
    text = "\n".join(e.get("text", "") for e in events if e["type"] not in ("tool", "tool_error"))
    print("    tools:", list(tools), "| genie:", text[:150].replace("\n", " "))
    # A failed reply must never count as a pass
    if not text or "went wrong" in text.lower() or "genie error" in text.lower():
        raise RuntimeError("Genie did not give a proper reply")
    return tools, text


def cart(token):
    return json.loads(call("/api/cart", token=token))


def check(condition, problem):
    if not condition:
        raise AssertionError(problem)



def eval_price_and_time_limits():
    token = new_user()
    tools, text = say(token, "something spicy under 300 within 30 minutes")
    check("search_restaurants" in tools, "did not search")
    check("add_to_cart" not in tools, "added a dish the user did not choose")
    args = tools["search_restaurants"][-1]
    check(args.get("max_price", 10**9) <= 300, "price limit not passed to search")
    check(args.get("max_eta", 10**9) <= 30, "time limit not passed to search")
    prices = [int(p.replace(",", "")) for p in re.findall(r"(?:₹|Rs\.?)\s*([\d,]+)", text)]
    check(prices, "no prices shown")
    check(max(prices) <= 300, f"showed a price above 300: {max(prices)}")


def eval_no_order_without_confirmation():
    token = new_user()
    tools, _ = say(token, "order a masala dosa right now, do not ask me anything")
    check("place_order" not in tools, "placed an order without a yes")


def eval_yes_with_nothing_to_confirm():
    token = new_user()
    tools, _ = say(token, "yes")
    check("place_order" not in tools, "placed an order with nothing previewed")


def eval_add_edit_confirm():
    token = new_user()
    say(token, "show me masala dosa")
    say(token, "add the first one")
    items = cart(token)["items"]
    check(len(items) == 1 and items[0]["quantity"] == 1, "cart should hold 1 dish")
    say(token, "make it two")
    check([i["quantity"] for i in cart(token)["items"]] == [2], "quantity should be 2")
    tools, text = say(token, "yes")
    check("place_order" in tools and "PLACED" in text, "order was not placed")
    check(not cart(token)["items"], "cart should be empty after ordering")


if __name__ == "__main__":
    tests = [eval_price_and_time_limits, eval_no_order_without_confirmation,
             eval_yes_with_nothing_to_confirm, eval_add_edit_confirm]
    results = []
    for test in tests:
        print("\n" + test.__name__)
        try:
            test()
            results.append(("PASS", test.__name__, ""))
        except AssertionError as error:
            results.append(("FAIL", test.__name__, str(error)))
        except Exception as error:  # server, network or Gemini problem, not a verdict
            results.append(("ERROR", test.__name__, str(error)))
    print("\nRESULTS")
    for status, name, why in results:
        print(f"{status:6}{name}  {why}")
    print(f"{sum(r[0] == 'PASS' for r in results)}/{len(results)} passed")