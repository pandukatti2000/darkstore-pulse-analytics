"""
All knobs for the synthetic DarkStore Pulse dataset live here.

Everything the generator "plants" (peaks, monsoon slow-downs, festival spikes,
weak stores, churn, the A/B effect) is a named number in this file, so it can be
explained — and changed — in one place.
"""

SEED = 2025

START_DATE = "2025-01-01"
END_DATE = "2025-12-31"          # inclusive
N_CUSTOMERS = 24_000             # sign-ups over the year (scaled-down business)

PROMISED_MINUTES = 10            # the "10-minute delivery" promise
DELIVERY_FEE = 30.0              # charged when cart subtotal < free-delivery threshold
DEFAULT_FREE_DELIVERY_THRESHOLD = 199.0

# ---------------------------------------------------------------------------
# Stores
#   demand        : relative demand (sign-ups and sessions scale with it)
#   avg_km        : typical delivery distance
#   pick_factor   : >1 means slower picking/packing (layout, staffing)
#   flood_risk    : extra slowdown on rainy days (ORR / low-lying areas)
#   cover_days    : how many days of forecast demand the store keeps on shelf
#   short_prob    : chance a replenishment arrives short (supplier / planning issues)
#   n_riders      : starting rider pool
# Planted weak spots:
#   Electronic City -> low demand + long distances      (SLA + growth laggard)
#   Whitefield, Bellandur -> flood-prone, slow in monsoon
#   Hebbal, Marathahalli  -> poor inventory planning     (stock-outs)
# ---------------------------------------------------------------------------
STORES = [
    # id, code,        name,                         locality,          opened,       sqft, lat,     lon,     demand, avg_km, pick, flood, cover, short, riders
    (1,  "BLR-KOR-01", "DarkStore Pulse Koramangala",  "Koramangala",     "2025-01-01", 4200, 12.9352, 77.6245, 1.35, 1.4, 1.00, 1.10, 2.6, 0.03, 14),
    (2,  "BLR-HSR-02", "DarkStore Pulse HSR Layout",   "HSR Layout",      "2025-01-01", 4000, 12.9116, 77.6389, 1.25, 1.5, 0.95, 1.10, 2.6, 0.03, 13),
    (3,  "BLR-IND-03", "DarkStore Pulse Indiranagar",  "Indiranagar",     "2025-01-01", 3800, 12.9719, 77.6412, 1.30, 1.4, 1.00, 1.05, 2.6, 0.03, 13),
    (4,  "BLR-JAY-04", "DarkStore Pulse Jayanagar",    "Jayanagar",       "2025-01-01", 3600, 12.9308, 77.5838, 1.00, 1.5, 0.95, 1.00, 2.5, 0.03, 10),
    (5,  "BLR-BTM-05", "DarkStore Pulse BTM Layout",   "BTM Layout",      "2025-01-01", 3400, 12.9166, 77.6101, 0.95, 1.3, 1.00, 1.05, 2.5, 0.04, 10),
    (6,  "BLR-BEL-06", "DarkStore Pulse Bellandur",    "Bellandur",       "2025-01-01", 3900, 12.9304, 77.6784, 1.10, 1.6, 1.05, 1.45, 2.4, 0.04, 12),
    (7,  "BLR-MAR-07", "DarkStore Pulse Marathahalli", "Marathahalli",    "2025-02-01", 3700, 12.9569, 77.7011, 0.95, 1.6, 1.10, 1.30, 1.2, 0.14, 10),
    (8,  "BLR-WHI-08", "DarkStore Pulse Whitefield",   "Whitefield",      "2025-03-01", 4100, 12.9698, 77.7500, 1.05, 2.0, 1.05, 1.50, 2.4, 0.04, 12),
    (9,  "BLR-JPN-09", "DarkStore Pulse JP Nagar",     "JP Nagar",        "2025-04-01", 3500, 12.9063, 77.5857, 0.90, 1.6, 1.00, 1.00, 2.5, 0.03, 9),
    (10, "BLR-MAL-10", "DarkStore Pulse Malleshwaram", "Malleshwaram",    "2025-05-01", 3300, 13.0035, 77.5710, 0.85, 1.4, 0.95, 1.00, 2.5, 0.03, 9),
    (11, "BLR-ELC-11", "DarkStore Pulse Electronic City", "Electronic City", "2025-07-01", 3600, 12.8452, 77.6602, 0.55, 2.4, 1.15, 1.20, 2.2, 0.05, 7),
    (12, "BLR-HEB-12", "DarkStore Pulse Hebbal",       "Hebbal",          "2025-09-01", 3500, 13.0358, 77.5970, 0.75, 1.8, 1.05, 1.15, 1.2, 0.15, 8),
]
STORE_COLS = ["store_id", "store_code", "store_name", "locality", "opened_date", "area_sqft",
              "latitude", "longitude", "demand", "avg_km", "pick_factor", "flood_risk",
              "cover_days", "short_prob", "n_riders"]

# Messy spellings customers type into the app. Used to plant inconsistent localities.
LOCALITY_VARIANTS = {
    "Koramangala":     ["koramangala", "Koramangla", "KORAMANGALA", "Koramangala 5th Block"],
    "HSR Layout":      ["HSR", "hsr layout", "H.S.R. Layout", "HSR Layout Sector 2"],
    "Indiranagar":     ["Indira Nagar", "indiranagar", "Indiranagar 2nd Stage"],
    "Jayanagar":       ["Jaya Nagar", "jayanagar", "Jayanagar 4th Block"],
    "BTM Layout":      ["BTM", "btm layout", "B.T.M Layout", "BTM 2nd Stage"],
    "Bellandur":       ["bellandur", "Belandur", "Bellandur ORR"],
    "Marathahalli":    ["Marathalli", "marathahalli", "Marthahalli"],
    "Whitefield":      ["White Field", "whitefield", "Whitefeild"],
    "JP Nagar":        ["J.P. Nagar", "jp nagar", "JP Nagar 6th Phase"],
    "Malleshwaram":    ["Malleswaram", "malleshwaram", "Malleshwaram West"],
    "Electronic City": ["Electronics City", "electronic city", "E-City", "Electronic City Phase 1"],
    "Hebbal":          ["hebbal", "Hebbala", "Hebbal Kempapura"],
}

# ---------------------------------------------------------------------------
# Catalogue: category -> (weight in baskets, gross margin, perishable?, products)
# Product tuple: (name, selling_price). MRP = selling price + small markup.
# Names are generic on purpose (no real brands).
# ---------------------------------------------------------------------------
CATEGORIES = {
    "Fruits & Vegetables": (0.18, 0.28, True, [
        ("Banana Robusta 1kg", 59), ("Onion 1kg", 42), ("Tomato 1kg", 38), ("Potato 1kg", 36),
        ("Coriander Bunch", 15), ("Green Chilli 100g", 12), ("Apple Shimla 4pc", 149),
        ("Pomegranate 2pc", 129), ("Carrot 500g", 32), ("Cucumber 500g", 28),
        ("Lemon 6pc", 25), ("Ginger 200g", 30), ("Watermelon 1pc", 89), ("Mango Alphonso 1kg", 299)]),
    "Dairy, Bread & Eggs": (0.20, 0.15, True, [
        ("Toned Milk 500ml", 27), ("Full Cream Milk 1L", 68), ("Curd 400g", 35),
        ("Paneer 200g", 90), ("Butter 100g", 58), ("Cheese Slices 200g", 140),
        ("Brown Bread 400g", 50), ("White Bread 400g", 40), ("Eggs 6pc", 48), ("Eggs 12pc", 92),
        ("Ghee 500ml", 330), ("Buttermilk 200ml", 15), ("Pav 6pc", 30)]),
    "Snacks & Munchies": (0.14, 0.30, False, [
        ("Potato Chips Salted 52g", 20), ("Masala Chips 90g", 40), ("Bhujia 200g", 55),
        ("Nachos 150g", 99), ("Roasted Peanuts 200g", 70), ("Cream Biscuits 120g", 30),
        ("Digestive Biscuits 250g", 60), ("Khakhra 200g", 75), ("Butter Popcorn 3pk", 99),
        ("Peri Peri Makhana 80g", 120), ("Namkeen Mixture 400g", 110), ("Banana Chips 200g", 85)]),
    "Cold Drinks & Juices": (0.10, 0.28, False, [
        ("Cola 750ml", 40), ("Lemon Soda 750ml", 40), ("Orange Juice 1L", 120),
        ("Mango Drink 600ml", 38), ("Tender Coconut Water 200ml", 55), ("Energy Drink 250ml", 125),
        ("Packaged Water 1L", 20), ("Cold Coffee 180ml", 45), ("Iced Tea 300ml", 40),
        ("Tonic Water 300ml", 60)]),
    "Staples": (0.08, 0.12, False, [
        ("Whole Wheat Atta 5kg", 265), ("Sona Masoori Rice 5kg", 399), ("Basmati Rice 1kg", 165),
        ("Toor Dal 1kg", 175), ("Moong Dal 500g", 85), ("Sugar 1kg", 52), ("Iodised Salt 1kg", 28),
        ("Sunflower Oil 1L", 155), ("Groundnut Oil 1L", 210), ("Rava 500g", 40), ("Poha 500g", 45),
        ("Ragi Flour 1kg", 75)]),
    "Instant & Frozen Food": (0.07, 0.25, False, [
        ("Instant Noodles 4pk", 56), ("Frozen Green Peas 500g", 95), ("Frozen Paratha 5pc", 99),
        ("Ready Upma Mix 200g", 65), ("Frozen French Fries 400g", 120), ("Cup Noodles 70g", 50),
        ("Penne Pasta 500g", 89), ("Idli Dosa Batter 1kg", 80), ("Frozen Veg Momos 10pc", 149),
        ("Tomato Soup Mix 50g", 55)]),
    "Personal Care": (0.06, 0.35, False, [
        ("Bath Soap 4x100g", 160), ("Shampoo 180ml", 185), ("Toothpaste 150g", 99),
        ("Toothbrush 2pk", 80), ("Hand Wash 200ml", 99), ("Face Wash 100ml", 175),
        ("Sanitary Pads 15pc", 199), ("Shaving Foam 200g", 220), ("Body Lotion 200ml", 245),
        ("Deodorant 150ml", 229)]),
    "Household & Cleaning": (0.06, 0.32, False, [
        ("Dishwash Liquid 500ml", 110), ("Detergent Powder 1kg", 135), ("Floor Cleaner 1L", 199),
        ("Toilet Cleaner 500ml", 99), ("Garbage Bags 30pc", 120), ("Kitchen Towels 2 Rolls", 140),
        ("Aluminium Foil 9m", 99), ("Mosquito Repellent Refill", 85), ("Scrub Pad 3pc", 50),
        ("Matchbox 10pk", 20), ("AA Batteries 4pk", 120)]),
    "Sweets & Chocolates": (0.05, 0.30, False, [
        ("Milk Chocolate 50g", 50), ("Dark Chocolate 100g", 140), ("Chocolate Gift Box 250g", 399),
        ("Kaju Katli 250g", 320), ("Gulab Jamun Tin 1kg", 210), ("Mysore Pak 250g", 180),
        ("Assorted Dry Fruits 500g", 549), ("Wafer Bar", 30), ("Rasgulla Tin 1kg", 199)]),
    "Pooja & Festive Needs": (0.02, 0.40, False, [
        ("Clay Diya Set 12pc", 120), ("Agarbatti 100g", 60), ("Camphor 50g", 75),
        ("Rangoli Colours 5pc", 99), ("Marigold Garland", 89), ("Pooja Oil 500ml", 110),
        ("Decorative String Lights 10m", 299), ("Mango Leaves Toran", 49)]),
    "Baby Care": (0.02, 0.20, False, [
        ("Baby Diapers M 20pc", 399), ("Baby Wipes 72pc", 149), ("Baby Lotion 200ml", 199),
        ("Baby Cereal 300g", 245)]),
    "Ice Creams": (0.02, 0.30, False, [
        ("Vanilla Tub 700ml", 199), ("Chocolate Cone", 60), ("Kulfi Stick", 40),
        ("Mango Bar", 35), ("Butterscotch Family Pack 1L", 249)]),
}

# "Dud" SKUs: listed in every store, almost nobody buys them -> dead stock.
# (category, name, price)
DUD_PRODUCTS = [
    ("Staples", "Imported Quinoa 500g", 349),
    ("Staples", "Truffle Oil 250ml", 899),
    ("Fruits & Vegetables", "Organic Kale 200g", 99),
    ("Sweets & Chocolates", "Sugar-free Jelly 100g", 120),
    ("Personal Care", "Beard Growth Serum 30ml", 449),
    ("Cold Drinks & Juices", "Matcha Powder 100g", 699),
]
DUD_POPULARITY = 0.02            # relative to a normal product's ~1.0

# Category-level monthly seasonality (month -> multiplier); unspecified = 1.0
CATEGORY_MONTH_SEASONALITY = {
    "Cold Drinks & Juices": {3: 1.3, 4: 1.6, 5: 1.6, 6: 1.1},
    "Ice Creams":           {3: 1.6, 4: 2.4, 5: 2.4, 6: 1.3, 12: 0.7, 1: 0.7},
    "Fruits & Vegetables":  {6: 1.1, 7: 1.1, 8: 1.1},
}

# ---------------------------------------------------------------------------
# Calendar effects
# ---------------------------------------------------------------------------
# Relative session intensity by hour of day (IST). Evening peak 18–21h.
HOUR_PROFILE = [0.25, 0.12, 0.06, 0.04, 0.04, 0.08, 0.35, 0.80, 1.10, 1.15, 0.95, 0.85,
                0.90, 0.85, 0.70, 0.70, 0.85, 1.10, 1.45, 1.75, 1.85, 1.60, 1.10, 0.60]
# Monday=0 ... Sunday=6. Weekends busier.
DOW_PROFILE = [0.92, 0.90, 0.92, 0.95, 1.05, 1.22, 1.25]
# Rain keeps people home -> slightly more app usage in monsoon months.
MONTH_PROFILE = {1: 0.95, 2: 0.95, 3: 1.00, 4: 1.00, 5: 1.00, 6: 1.05,
                 7: 1.07, 8: 1.07, 9: 1.06, 10: 1.03, 11: 1.00, 12: 1.02}

# Festivals (2025 dates). demand = multiplier on sessions; category_boost on basket mix;
# supply_stress multiplies stores' short-delivery probability (suppliers are stretched too).
FESTIVALS = [
    dict(name="Makar Sankranti", start="2025-01-13", end="2025-01-14", demand=1.30,
         category_boost={"Pooja & Festive Needs": 4, "Sweets & Chocolates": 2}, supply_stress=1.5),
    dict(name="Ugadi", start="2025-03-28", end="2025-03-30", demand=1.55,
         category_boost={"Pooja & Festive Needs": 6, "Sweets & Chocolates": 2.5,
                         "Fruits & Vegetables": 1.4}, supply_stress=2.0),
    dict(name="Ganesh Chaturthi", start="2025-08-25", end="2025-08-27", demand=1.40,
         category_boost={"Pooja & Festive Needs": 6, "Sweets & Chocolates": 2.5}, supply_stress=2.0),
    dict(name="Dussehra", start="2025-09-30", end="2025-10-02", demand=1.35,
         category_boost={"Pooja & Festive Needs": 4, "Sweets & Chocolates": 2}, supply_stress=1.5),
    dict(name="Diwali", start="2025-10-17", end="2025-10-22", demand=1.90,
         category_boost={"Pooja & Festive Needs": 8, "Sweets & Chocolates": 4,
                         "Household & Cleaning": 1.6}, supply_stress=2.5),
    dict(name="New Year's Eve", start="2025-12-31", end="2025-12-31", demand=1.70,
         category_boost={"Snacks & Munchies": 2.2, "Cold Drinks & Juices": 2.2,
                         "Ice Creams": 1.6}, supply_stress=1.5),
]

# ---------------------------------------------------------------------------
# Weather (Bengaluru): probability of a rainy day, and mean rainfall when it rains.
# ---------------------------------------------------------------------------
RAIN_PROB = {1: 0.03, 2: 0.03, 3: 0.08, 4: 0.20, 5: 0.35, 6: 0.45, 7: 0.50,
             8: 0.55, 9: 0.60, 10: 0.45, 11: 0.22, 12: 0.08}
RAIN_MEAN_MM = {1: 4, 2: 4, 3: 6, 4: 10, 5: 14, 6: 15, 7: 17, 8: 19,
                9: 22, 10: 18, 11: 10, 12: 5}
HEAVY_RAIN_MM = 30
MONSOON_MONTHS = {6, 7, 8, 9}

# ---------------------------------------------------------------------------
# Customers: three latent behaviour segments (not stored in the data —
# the RFM analysis has to rediscover them).
#   share, sessions per week while active, mean active lifetime (days), mean basket lines
# ---------------------------------------------------------------------------
SEGMENTS = {
    "power":      dict(share=0.12, sessions_per_week=3.0, lifetime_days=320, basket_lines=2.8),
    "regular":    dict(share=0.38, sessions_per_week=1.3, lifetime_days=150, basket_lines=2.3),
    "occasional": dict(share=0.50, sessions_per_week=0.45, lifetime_days=45, basket_lines=1.8),
}
ACQUISITION_CHANNELS = {"organic": 0.30, "referral": 0.18, "google_ads": 0.20,
                        "instagram_ads": 0.22, "offline_flyer": 0.10}
DEVICE_OS = {"android": 0.72, "ios": 0.28}
PAYMENT_METHODS = {"UPI": 0.64, "Card": 0.14, "COD": 0.14, "Wallet": 0.08}

# ---------------------------------------------------------------------------
# Funnel stage probabilities (per session)
# ---------------------------------------------------------------------------
P_VIEW = 0.86                    # session_start -> product_view
P_CART = 0.52                    # product_view  -> add_to_cart
P_CHECKOUT = 0.76                # add_to_cart   -> checkout
P_ORDER = 0.90                   # checkout      -> order_placed (no fee)
FEE_ORDER_PENALTY = 0.78         # multiply P_ORDER when a delivery fee applies
FIRST_SESSION_BOOST = dict(view=0.97, cart=0.80, checkout=0.88, order=0.95)

# Basket padding: if a cart is just below the free-delivery threshold, some customers
# add a cheap item to cross it. This is what makes the threshold move AOV.
PADDING_WINDOW = 70              # rupees below threshold where padding can happen
PADDING_PROB = 0.38

# ---------------------------------------------------------------------------
# A/B test: free-delivery threshold 199 (control) vs 149 (treatment)
# Randomised at customer level, 50/50, for customers active in the window.
# ---------------------------------------------------------------------------
EXPERIMENT = dict(
    experiment_id=1,
    experiment_name="Free delivery threshold 199 vs 149",
    hypothesis=("Lowering the free-delivery threshold from Rs 199 to Rs 149 increases "
                "session-to-order conversion enough to offset lower basket values and "
                "lost delivery-fee revenue."),
    start_date="2025-07-07",
    end_date="2025-08-03",
    control_threshold=199.0,
    treatment_threshold=149.0,
)

# ---------------------------------------------------------------------------
# Orders & delivery
# ---------------------------------------------------------------------------
FIRST_ORDER_DISCOUNT_PCT, FIRST_ORDER_DISCOUNT_CAP = 0.20, 50.0
PROMO_PROB, PROMO_PCT, PROMO_CAP = 0.08, 0.10, 75.0
CANCEL_PROB, CANCEL_PROB_HEAVY_RAIN_EXTRA = 0.018, 0.03

BASE_SPEED_KMPH = 24.0
# Travel-speed multipliers by hour (traffic). Evening peak is the slowest.
HOUR_SPEED = {h: 1.0 for h in range(24)}
HOUR_SPEED.update({0: 1.15, 1: 1.2, 2: 1.2, 3: 1.2, 4: 1.2, 5: 1.15, 6: 1.1,
                   8: 0.85, 9: 0.82, 10: 0.9, 17: 0.85, 18: 0.75, 19: 0.70, 20: 0.72, 21: 0.82})
MONSOON_ROAD_FACTOR = 0.90       # potholes / waterlogging slow riders all monsoon
RAIN_SPEED_FACTOR = 0.85         # any rain that day
HEAVY_RAIN_SPEED_FACTOR = 0.70   # heavy rain (further scaled by store flood_risk)
NEW_RIDER_DAYS, NEW_RIDER_SLOWDOWN = 21, 1.15
INCIDENT_PROB = 0.05             # address confusion, gate/lift waits, etc.
PICK_PACK_MEAN_MIN = 2.0         # picking + packing at the store
HANDOVER_MEAN_MIN = 1.0          # parking, gate, lift, handing over
