import math
import os
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from models import Dish, Restaurant, engine
from users import Token, User, hash_token

router = APIRouter(prefix="/api")
IST = timezone(timedelta(hours=5, minutes=30))
CENTRES = {"Bengaluru": (12.97, 77.59), "Mumbai": (19.08, 72.88), "Delhi": (28.61, 77.21),
           "Hyderabad": (17.39, 78.49), "Chennai": (13.08, 80.27), "Pune": (18.52, 73.86)}


bearer = HTTPBearer()


def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer)) -> User:
    with Session(engine) as db:
        row = db.get(Token, hash_token(cred.credentials))
        if not row:
            raise HTTPException(401, "Invalid or missing token")
        return db.get(User, row.user_id)


def dish_allowed(dish: Dish, user: User) -> bool:
    """Safety rule: diet and allergens. Cart and order code must use this too."""
    if set(dish.allergens) & set(user.allergens):
        return False
    if user.diet == "veg":
        return dish.veg_type == "veg"
    if user.diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    if user.diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    return True


def is_open_now(r: Restaurant) -> bool:
    if not r.is_open:
        return False
    if os.getenv("ENFORCE_HOURS") != "1":
        return True
    start, end = r.open_hours.split("-")
    now = datetime.now(IST).strftime("%H:%M")
    if start < end:
        return start <= now < end
    return now >= start or now < end  # past midnight, e.g. 18:00-02:00


def travel_minutes(r: Restaurant, city: str) -> int:
    lat, lng = CENTRES[city]  # assumes the user is at the city centre
    dx = (r.lng - lng) * 111 * math.cos(math.radians(lat))
    dy = (r.lat - lat) * 111
    return round(math.hypot(dx, dy) * 3)  # 3 minutes per km


@router.get("/restaurants")
def search_restaurants(cuisine: str | None = None, max_price: int | None = None,
                       min_rating: float = 0, max_eta: int | None = None,
                       veg_only: bool = False, user: User = Depends(current_user),
                       dish: str | None = None):
    query = select(Restaurant).where(Restaurant.city == user.city, Restaurant.rating >= min_rating)
    if cuisine:
        query = query.where(Restaurant.cuisine.ilike(cuisine))
    results = []
    with Session(engine) as db:
        for r in db.scalars(query):
            if not is_open_now(r):
                continue
            travel = travel_minutes(r, user.city)
            dishes = []
            for d in db.scalars(select(Dish).where(Dish.restaurant_id == r.id)):
                eta = d.prep_minutes + travel
                if (dish_allowed(d, user)
                        and (dish is None or all(w in d.name.lower() for w in dish.lower().split()))
                        and (not veg_only or d.veg_type == "veg")
                        and (max_price is None or d.price <= max_price)
                        and (max_eta is None or eta <= max_eta)):
                    dishes.append({"id": d.id, "name": d.name, "price": d.price,
                                   "spice_level": d.spice_level, "eta_minutes": eta})
            if dishes:
                # the description is left out on purpose: it can hold injected instructions
                results.append({"id": r.id, "name": r.name, "cuisine": r.cuisine,
                                "rating": r.rating, "dishes": dishes[:5]})
    return sorted(results, key=lambda x: -x["rating"])[:10]