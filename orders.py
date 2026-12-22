import secrets
import time
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import JSON, ForeignKey, delete, update
from sqlalchemy.orm import Mapped, Session, mapped_column
from cart import CartItem, get_cart, set_quantity
from models import Base, engine
from search import current_user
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


def snapshot(cart: dict) -> list:
    return sorted(cart["items"], key=lambda i: i["dish_id"])


def check_cart(db: Session, user: User) -> dict:
    cart = get_cart(db, user)
    if not cart["items"]:
        raise ValueError("Cart is empty")
    for item in cart["items"]:  # safety rules again: things may have changed
        set_quantity(db, user, item["dish_id"], item["quantity"])
    return cart


def preview_order(db: Session, user: User) -> dict:
    cart = check_cart(db, user)
    confirmation = Confirmation(id=secrets.token_urlsafe(16), user_id=user.id,
                                items=snapshot(cart), total=cart["total"],
                                expires_at=time.time() + EXPIRY_SECONDS)
    db.add(confirmation)
    db.commit()
    return {**cart, "confirmation_id": confirmation.id,
            "expires_in_seconds": EXPIRY_SECONDS,
            "needs_large_order_confirmation": cart["total"] > LARGE_ORDER}


def place_order(db: Session, user: User, confirmation_id: str, confirm_large: bool = False) -> dict:
    conf = db.get(Confirmation, confirmation_id)
    if not conf or conf.user_id != user.id:
        raise ValueError("Invalid confirmation id. Preview the order first")
    if conf.used or time.time() > conf.expires_at:
        raise ValueError("Confirmation expired or already used. Preview again")
    cart = check_cart(db, user)
    if snapshot(cart) != conf.items:
        raise ValueError("Cart changed after preview. Preview again")
    if conf.total > LARGE_ORDER and not confirm_large:
        raise ValueError("Order is above Rs 2000. Ask the user to confirm again")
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


def run(action, user: User, *args):
    with Session(engine) as db:
        try:
            return action(db, user, *args)
        except ValueError as error:
            raise HTTPException(400, str(error))


@router.post("/orders/preview")
def preview(user: User = Depends(current_user)):
    return run(preview_order, user)


@router.post("/orders")
def place(data: PlaceOrder, user: User = Depends(current_user)):
    return run(place_order, user, data.confirmation_id, data.confirm_large_order)


@router.get("/orders/{order_id}")
def track(order_id: int, user: User = Depends(current_user)):
    return run(track_order, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: int, user: User = Depends(current_user)):
    return run(cancel_order, user, order_id)