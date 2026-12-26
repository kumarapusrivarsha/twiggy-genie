import secrets
import time
from collections import Counter
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import JSON, ForeignKey, delete, select, update
from sqlalchemy.orm import Mapped, Session, mapped_column
from cart import CartItem, get_cart, set_quantity
from models import Base, Dish, Restaurant, engine
from search import current_user, dish_allowed, is_open_now
from users import User

# (status, seconds after placing) - a fast simulator for the demo
STEPS = [("PLACED", 0), ("ACCEPTED", 30), ("PREPARING", 60),
         ("OUT_FOR_DELIVERY", 120), ("DELIVERED", 180)]
EXPIRY_SECONDS = 300
LARGE_ORDER = 2000


class Confirmation(Base):
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    items: Mapped[list] = mapped_column(JSON)  # exactly what the user saw
    total: Mapped[int]
    expires_at: Mapped[float]
    used: Mapped[bool] = mapped_column(default=False)
    needs_budget_confirmation: Mapped[bool] = mapped_column(default=False)
    max_total: Mapped[int | None] = mapped_column(nullable=True)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    items: Mapped[list] = mapped_column(JSON)
    total: Mapped[int]
    placed_at: Mapped[float]
    cancelled: Mapped[bool] = mapped_column(default=False)


Base.metadata.create_all(engine)
router = APIRouter(prefix="/api")


class PlaceOrder(BaseModel):
    confirmation_id: str
    confirm_large_order: bool = False
    confirm_budget: bool = False


class PreviewOrder(BaseModel):
    max_total: int | None = Field(None, gt=0)


def snapshot(cart: dict) -> list:
    return sorted(cart["items"], key=lambda i: i["dish_id"])


def check_cart(db: Session, user: User, max_total: int | None = None) -> dict:
    cart = get_cart(db, user)
    if not cart["items"]:
        raise ValueError("Cart is empty")
    for item in cart["items"]:  # safety rules again: things may have changed
        set_quantity(db, user, item["dish_id"], item["quantity"])
    if max_total is not None and cart["total"] > max_total:
        raise ValueError(f"Cart total Rs {cart['total']} exceeds your Rs {max_total} limit")
    return cart


def preview_order(db: Session, user: User, max_total: int | None = None) -> dict:
    cart = check_cart(db, user, max_total)
    confirmation = Confirmation(id=secrets.token_urlsafe(16), user_id=user.id,
                                items=snapshot(cart), total=cart["total"],
                                expires_at=time.time() + EXPIRY_SECONDS,
                                needs_budget_confirmation=cart["total"] > user.budget,
                                max_total=max_total)
    db.add(confirmation)
    db.commit()
    return {**cart, "confirmation_id": confirmation.id,
            "expires_in_seconds": EXPIRY_SECONDS,
            "needs_large_order_confirmation": cart["total"] > LARGE_ORDER,
            "needs_budget_confirmation": confirmation.needs_budget_confirmation}


def place_order(db: Session, user: User, confirmation_id: str,
                confirm_large: bool = False, confirm_budget: bool = False) -> dict:
    conf = db.get(Confirmation, confirmation_id)
    if not conf or conf.user_id != user.id:
        raise ValueError("Invalid confirmation id. Preview the order first")
    if conf.used or time.time() > conf.expires_at:
        raise ValueError("Confirmation expired or already used. Preview again")
    cart = check_cart(db, user)
    if snapshot(cart) != conf.items:
        raise ValueError("Cart changed after preview. Preview again")
    if conf.max_total is not None and conf.total > conf.max_total:
        raise ValueError(f"Order exceeds the Rs {conf.max_total} total limit")
    if conf.total > LARGE_ORDER and not confirm_large:
        raise ValueError("Order is above Rs 2000. Ask the user to confirm again")
    if (conf.needs_budget_confirmation or conf.total > user.budget) and not confirm_budget:
        raise ValueError(f"Order exceeds your Rs {user.budget} usual budget. Ask the user to confirm again")
    # mark as used in one step, so two requests cannot both place it
    claimed = db.execute(update(Confirmation).where(
        Confirmation.id == confirmation_id, Confirmation.used.is_(False)).values(used=True))
    if claimed.rowcount != 1:
        raise ValueError("Confirmation already used")
    order = Order(user_id=user.id, items=conf.items, total=conf.total, placed_at=time.time())
    db.add(order)
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()
    return describe(order)


def describe(order: Order) -> dict:
    status = "CANCELLED"
    if not order.cancelled:
        age = time.time() - order.placed_at
        status = [name for name, after in STEPS if age >= after][-1]
    return {"order_id": order.id, "status": status, "total": order.total, "items": order.items}


def find_order(db: Session, user: User, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if not order or order.user_id != user.id:
        raise ValueError("Order not found")
    return order


def track_order(db: Session, user: User, order_id: int) -> dict:
    return describe(find_order(db, user, order_id))


def cancel_order(db: Session, user: User, order_id: int) -> dict:
    order = find_order(db, user, order_id)
    if describe(order)["status"] not in ("PLACED", "ACCEPTED"):
        raise ValueError("Too late to cancel")
    order.cancelled = True
    db.commit()
    return describe(order)


def get_favorites(db: Session, user: User) -> list[dict]:
    recent_orders = db.scalars(
        select(Order).where(
            Order.user_id == user.id, Order.cancelled.is_(False)
        ).order_by(Order.placed_at.desc()).limit(50)
    )
    counts: Counter[str] = Counter()
    for order in recent_orders:
        for item in order.items:
            counts[item["dish_id"]] += item["quantity"]

    favorites = []
    for dish_id, count in counts.most_common():
        dish = db.get(Dish, dish_id)
        if not dish or not dish_allowed(dish, user):
            continue
        restaurant = db.get(Restaurant, dish.restaurant_id)
        if (not restaurant or restaurant.city != user.city
                or not is_open_now(restaurant)):
            continue
        favorites.append({
            "dish_id": dish.id,
            "name": dish.name,
            "restaurant_id": restaurant.id,
            "restaurant_name": restaurant.name,
            "order_count": count,
        })
        if len(favorites) == 10:
            break
    return favorites


def run(action, user: User, *args):
    with Session(engine) as db:
        try:
            return action(db, user, *args)
        except ValueError as error:
            raise HTTPException(400, str(error))


@router.post("/orders/preview")
def preview(data: PreviewOrder | None = None, user: User = Depends(current_user)):
    return run(preview_order, user, data.max_total if data else None)


@router.post("/orders")
def place(data: PlaceOrder, user: User = Depends(current_user)):
    return run(place_order, user, data.confirmation_id, data.confirm_large_order, data.confirm_budget)


@router.get("/orders/{order_id}")
def track(order_id: int, user: User = Depends(current_user)):
    return run(track_order, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: int, user: User = Depends(current_user)):
    return run(cancel_order, user, order_id)