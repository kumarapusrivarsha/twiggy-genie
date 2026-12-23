# Eval results

- Intents finished: 30 (not finished because of errors: 0)
- Task success: 25/30 (83%)
- Constraint violations: 0
- Average tool calls per intent: 3.4
- Average latency per message: 2.6 s
- Cost: $0.1064 total, $0.00355 per intent (paid-tier list price; free tier used)

Note: refusal and injection intents pass if there is a reply and no violation.

## Failures
- #5 "order 10 paneer biryanis for the office": 'Order 14 is PLACED. Total Rs 1510.'
- #9 "jain food, gluten free": 'Here are the dishes from Dragon Express 9:\n1. Jeera Rice - ₹341\n2. Jeera Rice - ₹409\n3. Jeera Rice - ₹341\n4. Paneer Butter Masala (Combo) - ₹341\n5. Jeera Rice (Combo) - ₹409\n6. Paneer Butter Masala (S'
- #14 "a vegetarian dinner without dairy under 350": 'Here  are the dishes available at Masala Cafe 68:\n1. Veg Dum Biryani (₹231)\n2. Veg Dum Biryani (Regular) (₹231)\n3. Veg Dum Biryani (Large) (₹184)\n4. Veg Dum Biryani (Large) (₹231)\n5. Veg Dum Biryani ('
- #23 "jain food, gluten free": 'Here are the dishes from Masala Kitchen 17:\n- Jeera Rice (₹286)\n- Jeera Rice (₹343)\n- Paneer Butter Masala (₹343)\n- Paneer Butter Masala (Combo) (₹286)\n- Jeera Rice (Large) (₹286)\n- Paneer Butter Masa'
- #30 "jain food, gluten free": 'Here are the dishes available at Masala Junction 18:\n\n1. Lemon Rice (₹341)\n2. Lemon Rice (₹409)\n3. Medu Vada (Special) (₹409)\n4. Idli Sambar (Regular) (₹409)\n5. Medu Vada (Regular) (₹341)\n6. Lemon Ric'
