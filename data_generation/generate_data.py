"""
Synthetic data generator for DarkStore Pulse (fictional Bengaluru quick-commerce company).

Run from the repo root:
    python data_generation/generate_data.py

Output: data/raw/*.csv (dirty, as a source system would export them)
        data/raw/generation_manifest.json (row counts + every planted data-quality issue)

Pipeline (one function per step, run in this order):
    1. calendar + weather          -> hourly demand weights, rainfall per day
    2. stores, products, riders    -> master data
    3. customers                   -> sign-ups across stores/time, hidden behaviour segment
    4. app sessions                -> each customer's visits while "alive" (churn = end of life)
    5. A/B assignment              -> customers active during the test window, 50/50
    6. funnel + carts              -> view -> cart -> checkout -> order, basket contents
    7. inventory simulation        -> daily stock per store x product; items that are out
                                      of stock are removed from orders (lost sales)
    8. finalise orders             -> fees, discounts, totals, payment, cancellations
    9. deliveries                  -> rider, pick/pack/travel times vs the 10-min promise
   10. funnel events               -> one row per funnel stage reached
   11. plant data-quality issues   -> see dirty.py
Everything random flows from one seeded numpy Generator, so output is reproducible.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import config as C
from dirty import plant_data_quality_issues

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "raw"
TS_FMT = "%Y-%m-%d %H:%M:%S"
YEAR_START = pd.Timestamp(C.START_DATE)


# ---------------------------------------------------------------------------
# 1. Calendar and weather
# ---------------------------------------------------------------------------
def build_calendar():
    """One row per day with month, weekday and festival multipliers."""
    cal = pd.DataFrame({"date": pd.date_range(C.START_DATE, C.END_DATE, freq="D")})
    cal["month"] = cal["date"].dt.month
    cal["dow"] = cal["date"].dt.dayofweek
    cal["festival"] = ""
    cal["fest_demand"] = 1.0
    cal["supply_stress"] = 1.0
    for f in C.FESTIVALS:
        in_fest = cal["date"].between(f["start"], f["end"])
        cal.loc[in_fest, "festival"] = f["name"]
        cal.loc[in_fest, "fest_demand"] = f["demand"]
        cal.loc[in_fest, "supply_stress"] = f["supply_stress"]
    return cal


def hourly_weights(cal):
    """Relative session intensity for every hour of the year, normalised to mean 1."""
    day_w = (cal["dow"].map(lambda d: C.DOW_PROFILE[d])
             * cal["month"].map(C.MONTH_PROFILE)
             * cal["fest_demand"]).to_numpy()
    w = np.outer(day_w, np.array(C.HOUR_PROFILE)).ravel()   # day-major: index = day*24 + hour
    return w / w.mean()


def build_weather(rng, cal):
    rainy = rng.random(len(cal)) < cal["month"].map(C.RAIN_PROB).to_numpy()
    mean_mm = cal["month"].map(C.RAIN_MEAN_MM).to_numpy()
    mm = np.where(rainy, rng.gamma(shape=1.2, scale=mean_mm / 1.2), 0.0).round(1)
    return pd.DataFrame({"weather_date": cal["date"], "rainfall_mm": mm,
                         "is_heavy_rain": mm >= C.HEAVY_RAIN_MM})


# ---------------------------------------------------------------------------
# 2. Master data
# ---------------------------------------------------------------------------
def build_stores():
    stores = pd.DataFrame(C.STORES, columns=C.STORE_COLS)
    stores["opened_date"] = pd.to_datetime(stores["opened_date"])
    stores["open_day"] = (stores["opened_date"] - YEAR_START).dt.days
    stores["city"] = "Bengaluru"
    return stores


def build_products(rng):
    """Products with prices, costs and a base popularity used to fill baskets."""
    cat_names = list(C.CATEGORIES)
    categories = pd.DataFrame({"category_id": range(1, len(cat_names) + 1),
                               "category_name": cat_names})
    cat_id = dict(zip(cat_names, categories["category_id"]))

    rows = []
    for cat, (weight, margin, perishable, items) in C.CATEGORIES.items():
        pop = rng.lognormal(0, 0.6, len(items))
        pop = pop / pop.sum() * weight           # category weight split across its products
        for (name, price), p in zip(items, pop):
            rows.append((name, cat, price, margin, perishable, p, False))
    normal_mean_pop = np.mean([r[5] for r in rows])
    for cat, name, price in C.DUD_PRODUCTS:
        margin, perishable = C.CATEGORIES[cat][1], C.CATEGORIES[cat][2]
        rows.append((name, cat, price, margin, perishable, C.DUD_POPULARITY * normal_mean_pop, True))

    p = pd.DataFrame(rows, columns=["product_name", "category_name", "selling_price", "margin",
                                    "is_perishable", "popularity", "is_dud"])
    p.insert(0, "product_id", range(1, len(p) + 1))
    p["category_id"] = p["category_name"].map(cat_id)
    p["selling_price"] = p["selling_price"].astype(float)
    p["mrp"] = np.ceil(p["selling_price"] * rng.uniform(1.0, 1.15, len(p)))
    p["unit_cost"] = (p["selling_price"] * (1 - p["margin"]) * rng.uniform(0.92, 1.08, len(p))).round(2)
    return categories, p


def product_probabilities(cal, products):
    """P[day, product]: chance a basket line is this product on this day
    (base popularity x category seasonality x festival category boost)."""
    base = products["popularity"].to_numpy()
    cats = products["category_name"].to_numpy()
    P = np.tile(base, (len(cal), 1))
    for cat, by_month in C.CATEGORY_MONTH_SEASONALITY.items():
        mult = cal["month"].map(lambda m: by_month.get(m, 1.0)).to_numpy()
        P[:, cats == cat] *= mult[:, None]
    for f in C.FESTIVALS:
        days = cal.index[cal["festival"] == f["name"]]
        for cat, boost in f["category_boost"].items():
            P[np.ix_(days, np.where(cats == cat)[0])] *= boost
    return P / P.sum(axis=1, keepdims=True)


def build_riders(rng, stores):
    """Each store keeps a rider pool topped up monthly; riders churn (exponential tenure)."""
    end = pd.Timestamp(C.END_DATE)
    rows = []
    for s in stores.itertuples():
        pool = []
        for month_start in pd.date_range(s.opened_date, end, freq="MS").union([s.opened_date]):
            active = [r for r in pool if r["exit_date"] is None or r["exit_date"] > month_start]
            target = s.n_riders + (2 if month_start.month in (10, 11, 12) else 0)  # festive hiring
            for _ in range(target - len(active)):
                if month_start == s.opened_date:
                    join = month_start - pd.Timedelta(days=int(rng.integers(0, 8)))
                else:
                    join = month_start + pd.Timedelta(days=int(rng.integers(0, 7)))
                exit_ = join + pd.Timedelta(days=int(rng.exponential(160)))
                pool.append(dict(store_id=s.store_id, joined_date=join,
                                 exit_date=exit_ if exit_ <= end else None))
        rows.extend(pool)
    riders = pd.DataFrame(rows).sort_values(["joined_date", "store_id"], ignore_index=True)
    riders.insert(0, "rider_id", range(1, len(riders) + 1))
    riders["vehicle_type"] = rng.choice(["ev_scooter", "petrol_bike"], len(riders), p=[0.45, 0.55])
    riders["speed_factor"] = rng.lognormal(0, 0.10, len(riders))    # hidden: rider skill
    return riders


# ---------------------------------------------------------------------------
# 3. Customers
# ---------------------------------------------------------------------------
def build_customers(rng, stores, cal):
    """Sign-ups by store and day: store demand x launch buzz x company growth x festivals."""
    n_days = len(cal)
    day = np.arange(n_days)
    weights = np.zeros((len(stores), n_days))
    for i, s in enumerate(stores.itertuples()):
        since_open = day - s.open_day
        launch_buzz = 1 + 2.0 * np.exp(-np.clip(since_open, 0, None) / 25)
        growth = 1 + 0.8 * day / n_days
        weights[i] = np.where(since_open >= 0,
                              s.demand * launch_buzz * growth * cal["fest_demand"].to_numpy(), 0)
    flat = weights.ravel()
    pick = rng.choice(flat.size, size=C.N_CUSTOMERS, p=flat / flat.sum())
    store_idx, day_idx = np.divmod(pick, n_days)

    hour_p = np.array(C.HOUR_PROFILE) / sum(C.HOUR_PROFILE)
    hours = rng.choice(24, size=C.N_CUSTOMERS, p=hour_p)
    seconds = rng.integers(0, 3600, C.N_CUSTOMERS)
    signup_ts = YEAR_START + pd.to_timedelta(day_idx * 86400 + hours * 3600 + seconds, unit="s")

    seg_names = list(C.SEGMENTS)
    segment = rng.choice(seg_names, size=C.N_CUSTOMERS, p=[C.SEGMENTS[s]["share"] for s in seg_names])
    lifetime_mean = pd.Series(segment).map({k: v["lifetime_days"] for k, v in C.SEGMENTS.items()})
    lifetime_days = rng.exponential(lifetime_mean.to_numpy())

    cust = pd.DataFrame({
        "signup_ts": signup_ts,
        "home_store_id": stores["store_id"].to_numpy()[store_idx],
        "locality": stores["locality"].to_numpy()[store_idx],
        "acquisition_channel": rng.choice(list(C.ACQUISITION_CHANNELS), C.N_CUSTOMERS,
                                          p=list(C.ACQUISITION_CHANNELS.values())),
        "device_os": rng.choice(list(C.DEVICE_OS), C.N_CUSTOMERS, p=list(C.DEVICE_OS.values())),
        "segment": segment,                                     # hidden, not exported
        "churn_ts": signup_ts + pd.to_timedelta(lifetime_days, unit="D"),   # hidden
        "rate_mult": rng.lognormal(0, 0.35, C.N_CUSTOMERS),     # hidden: personal frequency
    }).sort_values("signup_ts", ignore_index=True)
    cust.insert(0, "customer_id", range(1, len(cust) + 1))
    return cust


# ---------------------------------------------------------------------------
# 4. Sessions
# ---------------------------------------------------------------------------
def build_sessions(rng, cust, hour_w):
    """Non-homogeneous Poisson process per customer between sign-up and churn.

    cum[i] = total weight of hours 0..i-1. A customer active from hour a to b expects
    rate * (cum(b) - cum(a)) sessions; drawing uniform points on the cumulative-weight
    axis and mapping them back to hours places sessions where demand is high
    (evenings, weekends, festivals)."""
    T = len(hour_w)
    cum = np.concatenate([[0.0], np.cumsum(hour_w)])

    def cum_at(h):                     # cumulative weight at fractional hour h
        i = np.clip(np.floor(h).astype(int), 0, T - 1)
        return cum[i] + hour_w[i] * (h - i)

    hours_since = lambda ts: (ts - YEAR_START).dt.total_seconds().to_numpy() / 3600
    start_h = hours_since(cust["signup_ts"]) + 0.5          # next visit at least 30 min later
    end_h = np.minimum(hours_since(cust["churn_ts"]), T - 0.5)
    exposure = np.clip(cum_at(end_h) - cum_at(start_h), 0, None)

    per_week = cust["segment"].map({k: v["sessions_per_week"] for k, v in C.SEGMENTS.items()})
    rate = per_week.to_numpy() / 168 * cust["rate_mult"].to_numpy()
    n = rng.poisson(rate * exposure)

    who = np.repeat(np.arange(len(cust)), n)
    u = cum_at(start_h)[who] + rng.random(who.size) * exposure[who]
    i = np.clip(np.searchsorted(cum, u, side="right") - 1, 0, T - 1)
    h = i + (u - cum[i]) / hour_w[i]

    repeat = pd.DataFrame({"cust_pos": who,
                           "session_start_ts": YEAR_START + pd.to_timedelta(h * 3600, unit="s"),
                           "is_first": False})
    first = pd.DataFrame({"cust_pos": np.arange(len(cust)),
                          "session_start_ts": cust["signup_ts"], "is_first": True})
    s = pd.concat([first, repeat], ignore_index=True)
    s["session_start_ts"] = s["session_start_ts"].dt.floor("s")
    s = s[s["session_start_ts"] < pd.Timestamp(C.END_DATE) + pd.Timedelta(hours=23, minutes=30)]

    c = cust.iloc[s["cust_pos"].to_numpy()]
    s["customer_id"] = c["customer_id"].to_numpy()
    s["store_id"] = c["home_store_id"].to_numpy()
    s["device_os"] = c["device_os"].to_numpy()
    s["segment"] = c["segment"].to_numpy()
    s = s.sort_values("session_start_ts", ignore_index=True)
    s.insert(0, "session_id", np.arange(1, len(s) + 1) + 1_000_000)
    s["day"] = (s["session_start_ts"] - YEAR_START).dt.days
    return s.drop(columns="cust_pos")


# ---------------------------------------------------------------------------
# 5. A/B assignment
# ---------------------------------------------------------------------------
def assign_experiment(rng, sessions):
    e = C.EXPERIMENT
    start, end = pd.Timestamp(e["start_date"]), pd.Timestamp(e["end_date"]) + pd.Timedelta(days=1)
    in_win = sessions["session_start_ts"].between(start, end, inclusive="left")
    first_in_win = (sessions[in_win].groupby("customer_id", as_index=False)["session_start_ts"].min()
                    .rename(columns={"session_start_ts": "assigned_ts"}))
    first_in_win["variant"] = np.where(rng.random(len(first_in_win)) < 0.5, "control", "treatment")
    first_in_win["experiment_id"] = e["experiment_id"]

    v = sessions["customer_id"].map(first_in_win.set_index("customer_id")["variant"])
    sessions["threshold"] = np.where(in_win & (v == "treatment"),
                                     e["treatment_threshold"], e["control_threshold"])
    return first_in_win[["experiment_id", "customer_id", "variant", "assigned_ts"]]


# ---------------------------------------------------------------------------
# 6. Funnel and carts
# ---------------------------------------------------------------------------
def merge_lines(lines):
    return lines.groupby(["sess_pos", "product_idx"], as_index=False)["quantity"].sum()


def run_funnel(rng, sessions, products, P, cal):
    """Decide how far each session gets, and what is in each cart."""
    n = len(sessions)
    first = sessions["is_first"].to_numpy()
    fb = C.FIRST_SESSION_BOOST
    r = rng.random((n, 4))
    viewed = r[:, 0] < np.where(first, fb["view"], C.P_VIEW)
    carted = viewed & (r[:, 1] < np.where(first, fb["cart"], C.P_CART))

    # --- cart contents ---
    cart_pos = np.where(carted)[0]
    seg_lines = sessions["segment"].map({k: v["basket_lines"] for k, v in C.SEGMENTS.items()}).to_numpy()
    festive = (cal["fest_demand"].to_numpy() > 1.3)[sessions["day"].to_numpy()]
    mean_lines = seg_lines[cart_pos] + np.where(festive[cart_pos], 0.8, 0.0)
    n_lines = 1 + rng.poisson(mean_lines - 1)
    line_sess = np.repeat(cart_pos, n_lines)
    line_day = sessions["day"].to_numpy()[line_sess]
    prod = np.empty(line_sess.size, dtype=int)
    order = np.argsort(line_day, kind="stable")
    bounds = np.searchsorted(line_day[order], np.arange(len(cal) + 1))
    for d in range(len(cal)):                         # sample products with that day's mix
        idx = order[bounds[d]:bounds[d + 1]]
        if idx.size:
            prod[idx] = rng.choice(len(products), size=idx.size, p=P[d])
    bulky = products["category_name"].isin(["Staples", "Baby Care"]).to_numpy()[prod]
    qty = np.where(bulky, 1, rng.choice([1, 2, 3], size=prod.size, p=[0.80, 0.15, 0.05]))
    lines = merge_lines(pd.DataFrame({"sess_pos": line_sess, "product_idx": prod, "quantity": qty}))

    price = products["selling_price"].to_numpy()
    threshold = sessions["threshold"].to_numpy()

    def subtotals(lns):
        return (lns["quantity"] * price[lns["product_idx"]]).groupby(lns["sess_pos"]).sum()

    # --- basket padding: carts just under the threshold sometimes add a cheap item ---
    sub = subtotals(lines)
    gap = threshold[sub.index] - sub.to_numpy()
    pad = (gap > 0) & (gap <= C.PADDING_WINDOW) & (rng.random(gap.size) < C.PADDING_PROB)
    filler = products[products["category_name"].isin(
        ["Snacks & Munchies", "Dairy, Bread & Eggs", "Sweets & Chocolates", "Cold Drinks & Juices"])
        & ~products["is_dud"] & (products["selling_price"] <= 120)].sort_values("selling_price")
    f_price, f_idx = filler["selling_price"].to_numpy(), filler.index.to_numpy()
    k = np.searchsorted(f_price, gap[pad]) + rng.integers(0, 3, pad.sum())
    k = np.clip(k, 0, len(f_price) - 1)
    extra = pd.DataFrame({"sess_pos": sub.index[pad], "product_idx": f_idx[k], "quantity": 1})
    lines = merge_lines(pd.concat([lines, extra], ignore_index=True))
    sub = subtotals(lines)

    # --- checkout and order decision; a delivery fee makes people abandon ---
    subtotal = np.zeros(n)
    subtotal[sub.index] = sub.to_numpy()
    checked_out = carted & (r[:, 2] < np.where(first, fb["checkout"], C.P_CHECKOUT))
    fee_applies = subtotal < threshold
    p_order = np.where(first, fb["order"], C.P_ORDER) * np.where(fee_applies, C.FEE_ORDER_PENALTY, 1.0)
    placed = checked_out & (r[:, 3] < p_order)

    # --- stage timestamps (seconds after the previous stage) ---
    t0 = sessions["session_start_ts"]
    secs = lambda lo, mean: pd.to_timedelta((lo + rng.exponential(mean, n)).round(), unit="s")
    sessions["view_ts"] = t0 + secs(5, 25)
    sessions["cart_ts"] = sessions["view_ts"] + secs(20, 90)
    sessions["checkout_ts"] = sessions["cart_ts"] + secs(10, 60)
    sessions["order_ts"] = sessions["checkout_ts"] + secs(15, 40)
    sessions["viewed"], sessions["carted"] = viewed, carted
    sessions["checked_out"], sessions["placed"] = checked_out, placed

    order_lines = lines[placed[lines["sess_pos"].to_numpy()]].reset_index(drop=True)
    return order_lines


# ---------------------------------------------------------------------------
# 7. Inventory simulation
# ---------------------------------------------------------------------------
def simulate_inventory(rng, stores, products, cal, sessions, order_lines):
    """Daily stock per store x product with a simple order-up-to policy.

    Each morning the store receives enough to reach  cover_days x forecast + safety,
    but some deliveries arrive short (worse in badly-run stores and during festivals).
    The forecast is an exponential average of *sales* (not demand), so a stock-out
    hides true demand and the store under-orders next time — a realistic trap.
    Order lines that exceed available stock are cut (lost sales)."""
    S, Np, Nd = len(stores), len(products), len(cal)
    store_pos = sessions["store_id"].to_numpy()[order_lines["sess_pos"]] - 1
    day = np.minimum(sessions["order_ts"].dt.normalize().sub(YEAR_START).dt.days.to_numpy()
                     [order_lines["sess_pos"]], Nd - 1)
    order_lines["store_pos"], order_lines["day"] = store_pos, day
    demand = np.zeros((S, Np, Nd), dtype=int)
    np.add.at(demand, (store_pos, order_lines["product_idx"].to_numpy(), day),
              order_lines["quantity"].to_numpy())

    open_day = stores["open_day"].to_numpy()
    perishable = products["is_perishable"].to_numpy()
    dud = products["is_dud"].to_numpy()
    cover = stores["cover_days"].to_numpy()[:, None] * np.where(perishable, 0.7, 1.0)[None, :]
    safety = np.where(dud, 6, 2)[None, :]
    short_p = stores["short_prob"].to_numpy()[:, None]
    stress = cal["supply_stress"].to_numpy()

    # planners' launch forecast: average demand of the first two weeks
    forecast = np.zeros((S, Np))
    for s in range(S):
        forecast[s] = demand[s, :, open_day[s]:open_day[s] + 14].mean(axis=1)

    opening = np.zeros((S, Np, Nd), dtype=int)
    received = np.zeros_like(opening)
    sold = np.zeros_like(opening)
    closing = np.zeros_like(opening)
    prev_close = np.zeros((S, Np), dtype=int)
    for d in range(Nd):
        is_open = (d >= open_day)[:, None]
        target = np.ceil(cover * forecast).astype(int) + safety
        want = np.maximum(target - prev_close, 0)
        short = rng.random((S, Np)) < short_p * stress[d]
        fill = np.where(short, rng.uniform(0.0, 0.4, (S, Np)), 1.0)
        rec = np.where(is_open, np.floor(want * fill).astype(int), 0)
        avail = prev_close + rec
        sld = np.minimum(demand[:, :, d], avail)
        opening[:, :, d], received[:, :, d], sold[:, :, d] = prev_close, rec, sld
        closing[:, :, d] = avail - sld
        forecast = np.where(is_open & (d >= open_day + 14)[:, None],
                            0.85 * forecast + 0.15 * sld, forecast)
        prev_close = closing[:, :, d]

    # cut order lines beyond available stock, first-come first-served within the day
    avail_all = opening + received
    ol = order_lines.assign(order_ts=sessions["order_ts"].to_numpy()[order_lines["sess_pos"]])
    ol = ol.sort_values("order_ts", kind="stable")
    ol["cum_qty"] = ol.groupby(["store_pos", "product_idx", "day"])["quantity"].cumsum()
    avail_line = avail_all[ol["store_pos"], ol["product_idx"], ol["day"]]
    ol["quantity"] = np.clip(avail_line - (ol["cum_qty"] - ol["quantity"]), 0, ol["quantity"])
    kept = ol[ol["quantity"] > 0].drop(columns=["cum_qty", "order_ts"]).sort_index()

    # long table, only for days each store was open
    s_idx, p_idx, d_idx = np.meshgrid(np.arange(S), np.arange(Np), np.arange(Nd), indexing="ij")
    mask = d_idx >= open_day[:, None, None]
    inv = pd.DataFrame({
        "snapshot_date": cal["date"].to_numpy()[d_idx[mask]],
        "store_id": stores["store_id"].to_numpy()[s_idx[mask]],
        "product_id": products["product_id"].to_numpy()[p_idx[mask]],
        "opening_qty": opening[mask], "received_qty": received[mask],
        "sold_qty": sold[mask], "closing_qty": closing[mask],
    }).sort_values(["snapshot_date", "store_id", "product_id"], ignore_index=True)
    lost_units = int(demand.sum() - sold.sum())
    return kept, inv, lost_units


# ---------------------------------------------------------------------------
# 8. Orders
# ---------------------------------------------------------------------------
def finalise_orders(rng, sessions, products, kept_lines, weather):
    price = products["selling_price"].to_numpy()
    kept_lines["unit_price"] = price[kept_lines["product_idx"]]
    kept_lines["line_amount"] = kept_lines["quantity"] * kept_lines["unit_price"]
    sub = kept_lines.groupby("sess_pos")["line_amount"].sum()

    # sessions whose every item was out of stock never become an order
    sessions["placed"] = False
    sessions.loc[sub.index, "placed"] = True
    o = sessions.loc[sub.index, ["session_id", "customer_id", "store_id", "order_ts", "threshold"]].copy()
    o["sess_pos"] = sub.index
    o["items_subtotal"] = sub.to_numpy().round(2)
    o["delivery_fee"] = np.where(o["items_subtotal"] < o["threshold"], C.DELIVERY_FEE, 0.0)

    o = o.sort_values("order_ts", kind="stable")
    is_first_order = ~o["customer_id"].duplicated()
    promo = rng.random(len(o)) < C.PROMO_PROB
    o["discount_amount"] = np.select(
        [is_first_order, promo],
        [np.minimum(o["items_subtotal"] * C.FIRST_ORDER_DISCOUNT_PCT, C.FIRST_ORDER_DISCOUNT_CAP),
         np.minimum(o["items_subtotal"] * C.PROMO_PCT, C.PROMO_CAP)], 0.0).round(2)
    o["total_amount"] = (o["items_subtotal"] + o["delivery_fee"] - o["discount_amount"]).round(2)
    o["payment_method"] = rng.choice(list(C.PAYMENT_METHODS), len(o), p=list(C.PAYMENT_METHODS.values()))

    heavy = (o["order_ts"].dt.normalize().map(weather.set_index("weather_date")["is_heavy_rain"])
             .fillna(False).astype(bool))
    p_cancel = C.CANCEL_PROB + np.where(heavy, C.CANCEL_PROB_HEAVY_RAIN_EXTRA, 0.0)
    o["order_status"] = np.where(rng.random(len(o)) < p_cancel, "cancelled", "delivered")
    o.insert(0, "order_id", np.arange(1, len(o) + 1) + 5_000_000)

    sess_to_order = o.set_index("sess_pos")["order_id"]
    items = kept_lines.assign(order_id=kept_lines["sess_pos"].map(sess_to_order),
                              product_id=products["product_id"].to_numpy()[kept_lines["product_idx"]])
    items = items.sort_values(["order_id", "product_id"], ignore_index=True)
    items.insert(0, "order_item_id", np.arange(1, len(items) + 1) + 9_000_000)
    return o.reset_index(drop=True), items


# ---------------------------------------------------------------------------
# 9. Deliveries
# ---------------------------------------------------------------------------
def build_deliveries(rng, orders, stores, riders, weather):
    n = len(orders)
    st = stores.set_index("store_id").loc[orders["store_id"]]
    ts = orders["order_ts"]
    hour = ts.dt.hour.to_numpy()
    date = ts.dt.normalize()
    wx = weather.set_index("weather_date")
    rain_mm = date.map(wx["rainfall_mm"]).fillna(0).to_numpy()
    heavy = date.map(wx["is_heavy_rain"]).fillna(False).astype(bool).to_numpy()
    monsoon = ts.dt.month.isin(C.MONSOON_MONTHS).to_numpy()

    # load: orders in this store-hour vs. the store's average busy hour
    slot = ts.dt.floor("h")
    per_slot = orders.groupby(["store_id", slot])["order_id"].transform("count").to_numpy()
    store_avg = (orders[hour >= 7].groupby(["store_id", slot[hour >= 7]]).size()
                 .groupby(level=0).mean())
    load = per_slot / orders["store_id"].map(store_avg).to_numpy()
    surge = np.clip(load - 1.5, 0, None)

    # rider: random active rider of that store on that day
    rider_id = np.zeros(n, dtype=int)
    day_key = pd.DataFrame({"store_id": orders["store_id"], "date": date})
    for (sid, d), idx in day_key.groupby(["store_id", "date"]).indices.items():
        pool = riders[(riders["store_id"] == sid) & (riders["joined_date"] <= d)
                      & (riders["exit_date"].isna() | (riders["exit_date"] > d))]
        if pool.empty:
            pool = riders[riders["store_id"] == sid]
        rider_id[idx] = rng.choice(pool["rider_id"].to_numpy(), size=len(idx))
    r = riders.set_index("rider_id").loc[rider_id]
    tenure_days = (date.to_numpy() - r["joined_date"].to_numpy()) / np.timedelta64(1, "D")

    pick = rng.gamma(4, C.PICK_PACK_MEAN_MIN / 4, n) * st["pick_factor"].to_numpy() * (1 + 0.15 * surge)
    wait = rng.exponential(0.6, n) + 1.0 * surge
    distance = np.clip(st["avg_km"].to_numpy() * rng.lognormal(0, 0.35, n), 0.3, 6.0).round(2)
    speed = (C.BASE_SPEED_KMPH * np.array([C.HOUR_SPEED[h] for h in hour])
             * np.where(monsoon, C.MONSOON_ROAD_FACTOR, 1.0)
             * np.where(heavy, C.HEAVY_RAIN_SPEED_FACTOR / st["flood_risk"].to_numpy(),
                        np.where(rain_mm > 2, C.RAIN_SPEED_FACTOR, 1.0))
             * r["speed_factor"].to_numpy()
             / np.where(tenure_days < C.NEW_RIDER_DAYS, C.NEW_RIDER_SLOWDOWN, 1.0))
    travel = distance / speed * 60
    handover = rng.gamma(2, C.HANDOVER_MEAN_MIN / 2, n)
    incident = np.where(rng.random(n) < C.INCIDENT_PROB, rng.uniform(3, 12, n), 0.0)

    mins = lambda x: pd.to_timedelta(np.round(x * 60), unit="s")
    packed = ts + mins(pick)
    picked_up = packed + mins(wait)
    delivered = picked_up + mins(travel + handover + incident)

    cancelled = (orders["order_status"] == "cancelled").to_numpy()
    d = pd.DataFrame({
        "delivery_id": np.arange(1, n + 1) + 7_000_000,
        "order_id": orders["order_id"].to_numpy(),
        "rider_id": pd.array(rider_id, dtype="Int64"),
        "promised_minutes": C.PROMISED_MINUTES,
        "packed_ts": packed.to_numpy(),
        "picked_up_ts": picked_up.where(~cancelled).to_numpy(),
        "delivered_ts": delivered.where(~cancelled).to_numpy(),
        "distance_km": distance,
    })
    d.loc[cancelled, "rider_id"] = pd.NA
    return d


# ---------------------------------------------------------------------------
# 10. Funnel events
# ---------------------------------------------------------------------------
def build_funnel_events(sessions):
    stages = [("session_start", None, "session_start_ts"), ("product_view", "viewed", "view_ts"),
              ("add_to_cart", "carted", "cart_ts"), ("checkout", "checked_out", "checkout_ts"),
              ("order_placed", "placed", "order_ts")]
    parts = []
    for name, flag, col in stages:
        s = sessions if flag is None else sessions[sessions[flag]]
        parts.append(pd.DataFrame({"session_id": s["session_id"], "event_type": name, "event_ts": s[col]}))
    ev = pd.concat(parts).sort_values(["event_ts", "session_id"], ignore_index=True)
    ev.insert(0, "event_id", np.arange(1, len(ev) + 1) + 20_000_000)
    return ev


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
def fmt_ts(df, cols, fmt=TS_FMT):
    for c in cols:
        df[c] = pd.to_datetime(df[c]).dt.strftime(fmt)
    return df


def main():
    rng = np.random.default_rng(C.SEED)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("1/10 calendar & weather")
    cal = build_calendar()
    hour_w = hourly_weights(cal)
    weather = build_weather(rng, cal)

    print("2/10 stores, products, riders")
    stores = build_stores()
    categories, products = build_products(rng)
    P = product_probabilities(cal, products)
    riders = build_riders(rng, stores)

    print("3/10 customers")
    cust = build_customers(rng, stores, cal)
    print("4/10 sessions")
    sessions = build_sessions(rng, cust, hour_w)
    print("5/10 A/B assignment")
    ab = assign_experiment(rng, sessions)
    print("6/10 funnel & carts")
    order_lines = run_funnel(rng, sessions, products, P, cal)
    print("7/10 inventory simulation")
    kept_lines, inventory, lost_units = simulate_inventory(rng, stores, products, cal, sessions, order_lines)
    print("8/10 orders")
    orders, items = finalise_orders(rng, sessions, products, kept_lines, weather)
    print("9/10 deliveries")
    deliveries = build_deliveries(rng, orders, stores, riders, weather)
    print("10/10 funnel events")
    events = build_funnel_events(sessions)

    e = C.EXPERIMENT
    tables = {
        "stores": fmt_ts(stores[["store_id", "store_code", "store_name", "locality", "city", "opened_date",
                                 "area_sqft", "latitude", "longitude"]].copy(), ["opened_date"], "%Y-%m-%d"),
        "categories": categories,
        "products": products[["product_id", "product_name", "category_id", "mrp", "selling_price",
                              "unit_cost", "is_perishable"]].copy(),
        "customers": fmt_ts(cust[["customer_id", "signup_ts", "locality", "home_store_id",
                                  "acquisition_channel"]].copy(), ["signup_ts"]),
        "riders": fmt_ts(riders[["rider_id", "store_id", "joined_date", "exit_date", "vehicle_type"]].copy(),
                         ["joined_date", "exit_date"], "%Y-%m-%d"),
        "weather_daily": fmt_ts(weather.copy(), ["weather_date"], "%Y-%m-%d"),
        "app_sessions": fmt_ts(sessions[["session_id", "customer_id", "store_id", "session_start_ts",
                                         "device_os"]].copy(), ["session_start_ts"]),
        "funnel_events": fmt_ts(events, ["event_ts"]),
        "orders": fmt_ts(orders[["order_id", "session_id", "customer_id", "store_id", "order_ts",
                                 "order_status", "payment_method", "items_subtotal", "delivery_fee",
                                 "discount_amount", "total_amount"]].copy(), ["order_ts"]),
        "order_items": items[["order_item_id", "order_id", "product_id", "quantity", "unit_price",
                              "line_amount"]].copy(),
        "deliveries": fmt_ts(deliveries, ["packed_ts", "picked_up_ts", "delivered_ts"]),
        "inventory_snapshots": fmt_ts(inventory, ["snapshot_date"], "%Y-%m-%d"),
        "experiments": pd.DataFrame([{k: e[k] for k in ["experiment_id", "experiment_name", "hypothesis",
                                      "start_date", "end_date", "control_threshold", "treatment_threshold"]}]),
        "ab_assignments": fmt_ts(ab, ["assigned_ts"]),
    }
    clean_counts = {name: len(df) for name, df in tables.items()}

    print("planting data-quality issues")
    tables, issues = plant_data_quality_issues(rng, tables)

    for name, df in tables.items():
        df.to_csv(OUT_DIR / f"{name}.csv", index=False)

    manifest = {
        "seed": C.SEED,
        "period": [C.START_DATE, C.END_DATE],
        "note": "Synthetic data. Counts are what the generator produced; issues are deliberately planted.",
        "rows_before_planting_issues": clean_counts,
        "rows_in_raw_csv": {name: len(df) for name, df in tables.items()},
        "lost_units_due_to_stockouts": lost_units,
        "planted_issues": issues,
    }
    (OUT_DIR / "generation_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest["rows_in_raw_csv"], indent=2))


if __name__ == "__main__":
    main()
