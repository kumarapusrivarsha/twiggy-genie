import secrets
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from cart import router as cart_router
from mcp_server import secured_mcp, server
from menu import router as menu_router
from models import engine, migrate_schema
from orders import router as order_router
from search import current_user, router as search_router
from users import Login, Profile, ProfileUpdate, Signup, User, check_password, hash_password, new_token

migrate_schema()


@asynccontextmanager
async def lifespan(app):
    async with server.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)


@app.post("/api/signup")
def signup(data: Signup):
    email = data.email.lower()
    with Session(engine) as db:
        if db.scalar(select(User).where(User.email == email)):
            raise HTTPException(409, "Email already registered")
        user = User(**data.model_dump(exclude={"email", "password"}),
                    email=email, password_hash=hash_password(data.password))
        db.add(user)
        db.commit()
        return {"token": new_token(db, user.id)}


@app.post("/api/login")
def login(data: Login):
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == data.email.lower()))
        if not user or not check_password(data.password, user.password_hash):
            raise HTTPException(401, "Wrong email or password")
        return {"token": new_token(db, user.id)}


@app.get("/api/profile")
def get_profile(user: User = Depends(current_user)):
    return {
        "name": user.name,
        "email": user.email,
        "address": user.address,
        "diet": user.diet,
        "allergens": user.allergens,
        "city": user.city,
        "budget": user.budget,
        "delivery_lat": user.delivery_lat,
        "delivery_lng": user.delivery_lng,
    }


@app.put("/api/profile")
def update_profile(data: ProfileUpdate, user: User = Depends(current_user)):
    with Session(engine) as db:
        stored_user = db.get(User, user.id)
        updates = data.model_dump()
        if data.name is None:
            updates.pop("name")
        for field, value in updates.items():
            setattr(stored_user, field, value)
        db.commit()
        return {
            "name": stored_user.name,
            "email": stored_user.email,
            "address": stored_user.address,
            "diet": stored_user.diet,
            "allergens": stored_user.allergens,
            "city": stored_user.city,
            "budget": stored_user.budget,
            "delivery_lat": stored_user.delivery_lat,
            "delivery_lng": stored_user.delivery_lng,
        }


@app.post("/api/eval/token")
def eval_token(profile: Profile):
    with Session(engine) as db:
        user = User(**profile.model_dump(),
                    email=f"eval-{secrets.token_hex(8)}@test.local",
                    password_hash=hash_password(secrets.token_urlsafe(16)),
                    address="Test address")
        db.add(user)
        db.commit()
        return {"token": new_token(db, user.id)}


for r in (search_router, menu_router, cart_router, order_router):
    app.include_router(r)
from web import router as web_router
app.include_router(web_router)
app.mount("/", secured_mcp)  # serves /mcp; keep this last
