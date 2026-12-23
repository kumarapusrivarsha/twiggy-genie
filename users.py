import hashlib
import re
import secrets
from typing import Literal
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, Session, mapped_column
from models import Base

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Allergen = Literal["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list] = mapped_column(JSON)
    city: Mapped[str]
    address: Mapped[str]
    budget: Mapped[int]


class Token(Base):
    __tablename__ = "tokens"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class Profile(BaseModel):
    diet: Diet
    allergens: list[Allergen] = []
    city: City
    budget: int = Field(500, gt=0)


class Signup(Profile):
    email: str = Field(min_length=3)
    password: str = Field(min_length=8)
    address: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, password: str) -> str:
        if not re.search(r"[A-Z]", password) or not re.search(r"[0-9]", password) or not re.search(r"[^A-Za-z0-9\s]", password):
            raise ValueError("Password must include an uppercase letter, a number, and a special character")
        return password


class Login(BaseModel):
    email: str
    password: str


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=salt.encode(), n=2**14, r=8, p=1)
    return f"{salt}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt = stored.split("$")[0]
    return secrets.compare_digest(hash_password(password, salt), stored)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token(db: Session, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    db.add(Token(token_hash=hash_token(token), user_id=user_id))
    db.commit()
    return token