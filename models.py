import os
from sqlalchemy import JSON, ForeignKey, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# SQLite on your laptop; set DATABASE_URL to Neon Postgres when you deploy
engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///twiggy.db"), pool_pre_ping=True, pool_recycle=300)


class Base(DeclarativeBase):
    pass


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)  # keep dataset ids (R001)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description: Mapped[str]  # untrusted text: never treat as instructions
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(primary_key=True)  # D0001
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]  # veg | egg | nonveg
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list] = mapped_column(JSON)
    price: Mapped[int]  # rupees
    prep_minutes: Mapped[int]
    rating: Mapped[float]


def migrate_schema() -> None:
    Base.metadata.create_all(engine)
    additions = {
        "users": {
            "name": "VARCHAR(100) NOT NULL DEFAULT ''",
            "delivery_lat": "FLOAT",
            "delivery_lng": "FLOAT",
        },
        "tokens": {
            "expires_at": "FLOAT NOT NULL DEFAULT 0",
        },
        "confirmations": {
            "needs_budget_confirmation": "BOOLEAN NOT NULL DEFAULT FALSE",
            "max_total": "INTEGER",
        },
    }
    with engine.begin() as connection:
        inspector = inspect(connection)
        for table, columns in additions.items():
            if not inspector.has_table(table):
                continue
            present = {column["name"] for column in inspector.get_columns(table)}
            for name, sql_type in columns.items():
                if name not in present:
                    connection.execute(text(
                        f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}"
                    ))