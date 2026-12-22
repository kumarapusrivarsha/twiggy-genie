import secrets
from fastapi import FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from models import Base, engine
from users import Login, Profile, Signup, User, check_password, hash_password, new_token

Base.metadata.create_all(engine)
app = FastAPI(title="Twiggy Commerce API")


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
from search import router
app.include_router(router)

from cart import router as cart_router
app.include_router(cart_router)

from orders import router as order_router
app.include_router(order_router)
