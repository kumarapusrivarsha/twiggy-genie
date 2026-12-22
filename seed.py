import json
from sqlalchemy.orm import Session
from models import Base, Dish, Restaurant, engine

Base.metadata.create_all(engine)  # create tables if missing

with Session(engine) as db:
    for model, path in [(Restaurant, "data/restaurants.json"), (Dish, "data/dishes.json")]:
        with open(path, encoding="utf-8") as f:
            for row in json.load(f):
                db.merge(model(**row))  # merge = safe to run twice
        db.commit()
    print(db.query(Restaurant).count(), "restaurants,", db.query(Dish).count(), "dishes")