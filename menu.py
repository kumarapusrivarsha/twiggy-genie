from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from models import Dish, Restaurant, engine
from search import current_user, dish_allowed, is_open_now
from users import User

router = APIRouter(prefix="/api")


def menu_for(db: Session, user: User, restaurant_id: str) -> dict:
    r = db.get(Restaurant, restaurant_id)
    if not r or r.city != user.city:
        raise ValueError("Restaurant not found in your city")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == r.id))
    return {"restaurant_id": r.id, "name": r.name, "is_open": is_open_now(r),
            "dishes": [{"id": d.id, "name": d.name, "price": d.price,
                        "spice_level": d.spice_level, "allergens": d.allergens}
                       for d in dishes if dish_allowed(d, user)]}


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: User = Depends(current_user)):
    with Session(engine) as db:
        try:
            return menu_for(db, user, restaurant_id)
        except ValueError as error:
            raise HTTPException(404, str(error))