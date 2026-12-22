from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from models import Base, Dish, Restaurant, engine
from search import current_user, dish_allowed, is_open_now
from users import User


class CartItem(Base):
    __tablename__ = "cart_items"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]


Base.metadata.create_all(engine)
router = APIRouter(prefix="/api")


class CartChange(BaseModel):
    dish_id: str
    quantity: int = Field(1, ge=0, le=50)  # 0 removes the dish


def get_cart(db: Session, user: User) -> dict:
    items, total = [], 0
    for item in db.scalars(select(CartItem).where(CartItem.user_id == user.id)):
        dish = db.get(Dish, item.dish_id)
        total += dish.price * item.quantity
        items.append({"dish_id": dish.id, "name": dish.name, "price": dish.price,
                      "quantity": item.quantity, "restaurant_id": dish.restaurant_id})
    return {"items": items, "total": total, "over_budget": total > user.budget}


def set_quantity(db: Session, user: User, dish_id: str, quantity: int) -> dict:
    item = db.get(CartItem, (user.id, dish_id))
    if quantity == 0:
        if item:
            db.delete(item)
    else:
        dish = db.get(Dish, dish_id)
        if not dish:
            raise ValueError("Dish not found")
        restaurant = db.get(Restaurant, dish.restaurant_id)
        if restaurant.city != user.city:
            raise ValueError("This restaurant does not deliver to your city")
        if not is_open_now(restaurant):
            raise ValueError("Restaurant is closed")
        if not dish_allowed(dish, user):
            raise ValueError("Dish breaks your diet or allergy rules")
        others = get_cart(db, user)["items"]
        if any(i["restaurant_id"] != dish.restaurant_id for i in others):
            raise ValueError("Cart has items from another restaurant. Remove them first")
        if item:
            item.quantity = quantity
        else:
            db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
    db.commit()
    return get_cart(db, user)


@router.get("/cart")
def view_cart(user: User = Depends(current_user)):
    with Session(engine) as db:
        return get_cart(db, user)


@router.post("/cart")
def change_cart(change: CartChange, user: User = Depends(current_user)):
    with Session(engine) as db:
        try:
            return set_quantity(db, user, change.dish_id, change.quantity)
        except ValueError as error:
            raise HTTPException(400, str(error))