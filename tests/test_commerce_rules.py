import os
import tempfile
import time
import unittest
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

_test_directory = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_test_directory.name, "test.db")).replace("\\", "/")

from cart import CartItem, set_quantity
from models import Base, Dish, Restaurant, engine
from orders import Order, get_favorites, place_order, preview_order
from search import dish_allowed, is_open_now, travel_minutes
from sqlalchemy.orm import Session
from pydantic import ValidationError
from users import Profile, ProfileUpdate, Signup, Token, User, new_token
from mcp_server import find_user
from main import eval_token, get_profile, signup, update_profile
from web import TrackRequest, order_events

IST_TEST_TZ = timezone(timedelta(hours=5, minutes=30))


class CommerceRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(engine)

    def setUp(self):
        with Session(engine) as db:
            db.query(CartItem).delete()
            db.query(Order).delete()
            db.query(Token).delete()
            db.query(Dish).delete()
            db.query(Restaurant).delete()
            db.query(User).delete()
            db.commit()

    def make_user(self, **overrides):
        values = {
            "name": "Test User",
            "email": "test@example.com",
            "password_hash": "unused",
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "address": "Test address",
            "budget": 100,
            "delivery_lat": 12.97,
            "delivery_lng": 77.59,
        }
        values.update(overrides)
        return User(**values)

    def make_restaurant(self):
        return Restaurant(
            id="R001", name="Test Kitchen", city="Bengaluru", cuisine="South Indian",
            description="Test data", lat=12.98, lng=77.60, rating=4.5,
            open_hours="00:00-23:59", is_open=True, price_band=1,
        )

    def make_dish(self, restaurant_id="R001", **overrides):
        values = {
            "id": "D0001", "restaurant_id": restaurant_id, "name": "Masala Dosa",
            "veg_type": "veg", "jain_friendly": True, "spice_level": 2,
            "allergens": [], "price": 150, "prep_minutes": 10, "rating": 4.5,
        }
        values.update(overrides)
        return Dish(**values)

    def test_delivery_distance_uses_saved_coordinates(self):
        restaurant = self.make_restaurant()
        center_user = self.make_user()
        farther_user = self.make_user(delivery_lat=13.1, delivery_lng=77.7)
        self.assertGreater(travel_minutes(restaurant, farther_user),
                           travel_minutes(restaurant, center_user))

    def test_open_hours_are_enforced_including_overnight_ranges(self):
        restaurant = self.make_restaurant()
        self.assertTrue(is_open_now(restaurant, datetime(2026, 12, 26, 18, 30, tzinfo=IST_TEST_TZ)))
        restaurant.open_hours = "18:00-02:00"
        self.assertTrue(is_open_now(restaurant, datetime(2026, 12, 26, 21, 0, tzinfo=IST_TEST_TZ)))
        self.assertFalse(is_open_now(restaurant, datetime(2026, 12, 26, 5, 0, tzinfo=IST_TEST_TZ)))
        restaurant.is_open = False
        self.assertFalse(is_open_now(restaurant, datetime(2026, 12, 26, 21, 0, tzinfo=IST_TEST_TZ)))

    def test_diet_and_allergen_rules_remain_server_side(self):
        user = self.make_user()
        unsafe = self.make_dish(allergens=["peanut"])
        non_veg = self.make_dish(veg_type="nonveg")
        self.assertFalse(dish_allowed(unsafe, user))
        self.assertFalse(dish_allowed(non_veg, user))
        user.diet = "jain"
        self.assertFalse(dish_allowed(self.make_dish(jain_friendly=False), user))

    def test_cart_rejects_allergen_dishes_and_closed_restaurants(self):
        user = self.make_user()
        restaurant = self.make_restaurant()
        unsafe = self.make_dish(allergens=["peanut"])
        closed_restaurant = self.make_restaurant()
        closed_restaurant.id = "R002"
        closed_restaurant.is_open = False
        closed_dish = self.make_dish(id="D0002", restaurant_id="R002")
        with Session(engine) as db:
            db.add_all([user, restaurant, unsafe, closed_restaurant, closed_dish])
            db.flush()
            with self.assertRaisesRegex(ValueError, "allergy"):
                set_quantity(db, user, unsafe.id, 1)
            with self.assertRaisesRegex(ValueError, "closed"):
                set_quantity(db, user, closed_dish.id, 1)

    def test_profile_requires_coordinate_pairs(self):
        with self.assertRaises(ValidationError):
            Profile(diet="veg", city="Bengaluru", delivery_lat=12.97)

    def test_signup_normalizes_name_and_supports_legacy_requests(self):
        signup = Signup(
            name="  Asha Rao  ", email="asha@example.com", password="StrongPass1!",
            address="Test address", diet="veg", city="Bengaluru",
        )
        self.assertEqual(signup.name, "Asha Rao")
        legacy_signup = Signup(
            email="legacy@example.com", password="StrongPass1!",
            address="Test address", diet="veg", city="Bengaluru",
        )
        self.assertEqual(legacy_signup.name, "")

    def test_signup_saves_name_and_email_to_profile(self):
        response = signup(Signup(
            name="Asha Rao", email="Asha@example.com", password="StrongPass1!",
            address="Test address", diet="veg", city="Bengaluru",
        ))
        user = find_user({"authorization": "Bearer " + response["token"]})
        profile = get_profile(user)
        self.assertEqual(profile["name"], "Asha Rao")
        self.assertEqual(profile["email"], "asha@example.com")

    def test_bearer_token_is_accepted_then_rejected_after_expiry(self):
        user = self.make_user()
        with Session(engine) as db:
            db.add(user)
            db.flush()
            token = new_token(db, user.id)
            user_id = user.id
        self.assertEqual(find_user({"authorization": f"bearer {token}"}).id, user_id)
        with Session(engine) as db:
            db.query(Token).filter_by(user_id=user_id).update({"expires_at": 0})
            db.commit()
        self.assertIsNone(find_user({"authorization": f"Bearer {token}"}))

    def test_eval_token_contract_and_profile_update(self):
        response = eval_token(Profile(
            diet="jain", allergens=["peanut"], city="Pune", budget=420,
            delivery_lat=18.52, delivery_lng=73.86,
        ))
        self.assertIn("token", response)
        user = find_user({"authorization": "Bearer " + response["token"]})
        self.assertEqual(get_profile(user)["diet"], "jain")
        self.assertEqual(get_profile(user)["email"], user.email)
        self.assertEqual(get_profile(user)["name"], "")
        update_profile(ProfileUpdate(
            name="Asha Rao", address="New address", diet="veg", allergens=[],
            city="Pune", budget=600,
        ), user)
        updated = find_user({"authorization": "Bearer " + response["token"]})
        self.assertEqual(get_profile(updated)["budget"], 600)
        self.assertEqual(get_profile(updated)["name"], "Asha Rao")
        self.assertIsNone(get_profile(updated)["delivery_lat"])

        update_profile(ProfileUpdate(
            address="Second address", diet="veg", allergens=[], city="Pune", budget=600,
        ), updated)
        updated = find_user({"authorization": "Bearer " + response["token"]})
        self.assertEqual(get_profile(updated)["name"], "Asha Rao")

    def test_profile_update_persists_delivery_coordinates(self):
        user = self.make_user(delivery_lat=None, delivery_lng=None)
        with Session(engine) as db:
            db.add(user)
            db.flush()
            token = new_token(db, user.id)
        user = find_user({"authorization": "Bearer " + token})

        update_profile(ProfileUpdate(
            name="Test User", address="Test address", diet="veg", allergens=[],
            city="Bengaluru", budget=500, delivery_lat=12.98, delivery_lng=77.60,
        ), user)

        with Session(engine) as db:
            saved_user = db.query(User).filter_by(id=user.id).one()
            profile = get_profile(saved_user)
        self.assertEqual(profile["delivery_lat"], 12.98)
        self.assertEqual(profile["delivery_lng"], 77.60)

    def test_favorites_use_order_history_and_filter_current_safety_preferences(self):
        user = self.make_user(allergens=["peanut"])
        restaurant = self.make_restaurant()
        favorite = self.make_dish()
        unsafe = self.make_dish(
            id="D0002", name="Peanut Dosa", allergens=["peanut"])
        with Session(engine) as db:
            db.add_all([user, restaurant, favorite, unsafe])
            db.flush()
            user_id = user.id
            db.add_all([
                Order(user_id=user.id, items=[
                    {"dish_id": favorite.id, "quantity": 2},
                    {"dish_id": unsafe.id, "quantity": 1},
                ], total=450, placed_at=time.time() - 10),
                Order(user_id=user.id, items=[
                    {"dish_id": favorite.id, "quantity": 1},
                ], total=150, placed_at=time.time() - 5),
            ])
            db.commit()
        with Session(engine) as db:
            favorites = get_favorites(db, db.get(User, user_id))
        self.assertEqual([item["dish_id"] for item in favorites], ["D0001"])
        self.assertEqual(favorites[0]["order_count"], 3)

    def test_order_event_stream_emits_current_status(self):
        user = self.make_user()
        restaurant = self.make_restaurant()
        dish = self.make_dish()
        with Session(engine) as db:
            db.add_all([user, restaurant, dish])
            db.flush()
            order = Order(user_id=user.id, items=[{
                "dish_id": dish.id, "name": dish.name, "price": dish.price,
                "quantity": 1, "restaurant_id": restaurant.id,
            }], total=dish.price, placed_at=time.time() - 181)
            db.add(order)
            db.commit()
            order_id, user_id = order.id, user.id
        with Session(engine) as db:
            stored_user = db.get(User, user_id)

        async def collect():
            response = await order_events(TrackRequest(order_id=order_id), stored_user)
            return [chunk async for chunk in response.body_iterator]

        chunks = asyncio.run(collect())
        first_event = chunks[0].decode() if isinstance(chunks[0], bytes) else chunks[0]
        self.assertIn('data: {"type": "order_status"', first_event)
        self.assertIn('"status": "DELIVERED"', first_event)

    def test_preview_enforces_explicit_total_limit(self):
        user = self.make_user()
        restaurant = self.make_restaurant()
        dish = self.make_dish()
        with Session(engine) as db:
            db.add_all([user, restaurant, dish])
            db.flush()
            set_quantity(db, user, dish.id, 1)
            with self.assertRaisesRegex(ValueError, "exceeds your Rs 120 limit"):
                preview_order(db, user, max_total=120)

    def test_order_over_profile_budget_requires_second_consent(self):
        user = self.make_user()
        restaurant = self.make_restaurant()
        dish = self.make_dish()
        with Session(engine) as db:
            db.add_all([user, restaurant, dish])
            db.flush()
            set_quantity(db, user, dish.id, 1)
            preview = preview_order(db, user)
            self.assertTrue(preview["needs_budget_confirmation"])
            with self.assertRaisesRegex(ValueError, "Ask the user to confirm again"):
                place_order(db, user, preview["confirmation_id"])
            result = place_order(
                db, user, preview["confirmation_id"], confirm_budget=True)
            self.assertEqual(result["status"], "PLACED")

    def test_budget_change_after_preview_cannot_bypass_second_consent(self):
        user = self.make_user(budget=200)
        restaurant = self.make_restaurant()
        dish = self.make_dish()
        with Session(engine) as db:
            db.add_all([user, restaurant, dish])
            db.flush()
            set_quantity(db, user, dish.id, 1)
            preview = preview_order(db, user)
            self.assertFalse(preview["needs_budget_confirmation"])
            user.budget = 100
            db.commit()
            with self.assertRaisesRegex(ValueError, "Ask the user to confirm again"):
                place_order(db, user, preview["confirmation_id"])

    @classmethod
    def tearDownClass(cls):
        engine.dispose()
        _test_directory.cleanup()


if __name__ == "__main__":
    unittest.main()
