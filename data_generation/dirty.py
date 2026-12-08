"""
Plant realistic data-quality problems into the generated tables.

Each function damages one table in one specific way and returns how many rows it
touched. Everything is logged into the manifest so the cleaning step (Phase 2) can be
checked against ground truth: "we planted N duplicates — did our SQL find N?"

The cleaning SQL must *detect* these from the data itself; the manifest is only used
afterwards to verify the cleaning worked.
"""
import numpy as np
import pandas as pd

import config as C


def _sample(rng, df, frac=None, n=None, mask=None):
    """Random row labels to damage (optionally only among rows where mask is True)."""
    pool = df.index if mask is None else df.index[mask]
    k = n if n is not None else int(round(len(pool) * frac))
    return rng.choice(pool, size=min(k, len(pool)), replace=False)


def _duplicate_rows(rng, df, frac):
    """Exact duplicate rows (same primary key), e.g. a retried export or double ingestion."""
    dup = df.loc[_sample(rng, df, frac=frac)]
    return pd.concat([df, dup], ignore_index=True).sample(frac=1, random_state=int(rng.integers(1e9))) \
             .reset_index(drop=True), len(dup)


def plant_data_quality_issues(rng, t):
    issues = []

    def log(table, issue, rows, detect_hint):
        issues.append(dict(table=table, issue=issue, rows_affected=int(rows), how_to_detect=detect_hint))

    # ---------------- customers ----------------
    c = t["customers"]
    idx = _sample(rng, c, frac=0.15)
    c.loc[idx, "locality"] = [rng.choice(C.LOCALITY_VARIANTS[loc]) for loc in c.loc[idx, "locality"]]
    log("customers", "inconsistent locality spelling / casing / sub-locality suffix", len(idx),
        "SELECT locality, COUNT(*) ... GROUP BY locality -> more than 12 distinct values")
    idx = _sample(rng, c, frac=0.03)
    c.loc[idx, "acquisition_channel"] = np.nan
    log("customers", "missing acquisition_channel", len(idx), "acquisition_channel IS NULL")
    t["customers"], n = _duplicate_rows(rng, c, 0.005)
    log("customers", "exact duplicate rows", n, "GROUP BY customer_id HAVING COUNT(*) > 1")

    # ---------------- products ----------------
    p = t["products"]
    idx = _sample(rng, p, n=3)
    p["unit_cost"] = p["unit_cost"].astype(object)
    p.loc[idx, "unit_cost"] = np.nan
    log("products", "missing unit_cost", len(idx), "unit_cost IS NULL")
    idx = _sample(rng, p, n=2, mask=p["mrp"] > p["selling_price"])
    p.loc[idx, ["mrp", "selling_price"]] = p.loc[idx, ["selling_price", "mrp"]].to_numpy()
    log("products", "mrp and selling_price swapped (selling_price > mrp)", len(idx),
        "selling_price > mrp")

    # ---------------- app_sessions ----------------
    s = t["app_sessions"]
    idx = _sample(rng, s, frac=0.05)
    s.loc[idx, "device_os"] = [rng.choice(["Android", "ANDROID", " android"] if v == "android"
                                          else ["iOS", "IOS", "ios "]) for v in s.loc[idx, "device_os"]]
    log("app_sessions", "inconsistent device_os casing / whitespace", len(idx),
        "SELECT DISTINCT device_os -> more than 2 values")

    # ---------------- funnel_events ----------------
    t["funnel_events"], n = _duplicate_rows(rng, t["funnel_events"], 0.005)
    log("funnel_events", "exact duplicate rows", n, "GROUP BY event_id HAVING COUNT(*) > 1")

    # ---------------- orders ----------------
    o = t["orders"]
    idx = _sample(rng, o, frac=0.003)
    o.loc[idx, "order_ts"] = pd.to_datetime(o.loc[idx, "order_ts"]).dt.strftime("%d-%m-%Y %H:%M:%S")
    log("orders", "order_ts in DD-MM-YYYY format (legacy POS export)", len(idx),
        "order_ts !~ '^\\d{4}-' (does not start with a 4-digit year)")
    idx = _sample(rng, o, n=25, mask=o["order_ts"].str.match(r"^\d{4}-"))
    o.loc[idx, "order_ts"] = "1970-01-01 05:30:00"
    log("orders", "order_ts defaulted to Unix epoch (1970-01-01 05:30 IST)", len(idx),
        "order_ts < '2025-01-01'; true time recoverable from funnel_events.order_placed")
    idx = _sample(rng, o, frac=0.10)
    o.loc[idx, "payment_method"] = [
        rng.choice([x for x in (v.lower(), v.upper(), f" {v} ") if x != v])   # must differ from clean value
        for v in o.loc[idx, "payment_method"]]
    log("orders", "inconsistent payment_method casing / whitespace", len(idx),
        "SELECT DISTINCT payment_method -> more than 4 values")
    idx = _sample(rng, o, frac=0.002)
    o["total_amount"] = o["total_amount"].astype(object)
    o.loc[idx, "total_amount"] = np.nan
    log("orders", "missing total_amount", len(idx),
        "total_amount IS NULL; recompute = items_subtotal + delivery_fee - discount_amount")
    t["orders"], n = _duplicate_rows(rng, o, 0.004)
    log("orders", "exact duplicate rows", n, "GROUP BY order_id HAVING COUNT(*) > 1")

    # ---------------- order_items ----------------
    oi = t["order_items"]
    idx = _sample(rng, oi, n=30, mask=oi["quantity"] >= 1)
    oi.loc[idx, "quantity"] = -oi.loc[idx, "quantity"]
    log("order_items", "negative quantity (sign error; line_amount still positive)", len(idx),
        "quantity <= 0; line_amount / unit_price gives the true quantity")
    orphan = oi.loc[_sample(rng, oi, n=15, mask=oi["quantity"] >= 1)].copy()
    orphan["order_item_id"] = np.arange(len(orphan)) + 9_900_000
    orphan["order_id"] = np.arange(len(orphan)) + 5_900_000
    oi = pd.concat([oi, orphan], ignore_index=True)
    log("order_items", "orphan rows (order_id not in orders)", len(orphan),
        "LEFT JOIN orders ... WHERE orders.order_id IS NULL")
    t["order_items"], n = _duplicate_rows(rng, oi, 0.003)
    log("order_items", "exact duplicate rows", n, "GROUP BY order_item_id HAVING COUNT(*) > 1")

    # ---------------- deliveries ----------------
    d = t["deliveries"]
    done = d["delivered_ts"].notna()
    idx = _sample(rng, d, frac=0.005, mask=done)
    d.loc[idx, "delivered_ts"] = np.nan
    log("deliveries", "missing delivered_ts for a delivered order (missed scan)", len(idx),
        "orders.order_status = 'delivered' AND delivered_ts IS NULL")
    done = d["delivered_ts"].notna()
    idx = _sample(rng, d, frac=0.002, mask=done)
    skew = pd.to_timedelta(rng.integers(60, 1800, len(idx)), unit="s")
    d.loc[idx, "delivered_ts"] = (pd.to_datetime(d.loc[idx, "picked_up_ts"]) - skew).dt.strftime("%Y-%m-%d %H:%M:%S")
    log("deliveries", "delivered_ts before picked_up_ts (device clock skew)", len(idx),
        "delivered_ts < picked_up_ts")
    done_untouched = d["delivered_ts"].notna() & ~d.index.isin(idx)   # not already clock-skewed
    idx = _sample(rng, d, n=40, mask=done_untouched)
    late = pd.to_timedelta(rng.integers(6 * 3600, 30 * 3600, len(idx)), unit="s")
    d.loc[idx, "delivered_ts"] = (pd.to_datetime(d.loc[idx, "delivered_ts"]) + late).dt.strftime("%Y-%m-%d %H:%M:%S")
    log("deliveries", "absurd duration (rider marked delivered hours later)", len(idx),
        "delivered_ts - order_ts > 3 hours")
    idx = _sample(rng, d, n=20, mask=d["rider_id"].notna())
    d.loc[idx, "rider_id"] = 9999
    log("deliveries", "unknown rider_id 9999 (not in riders)", len(idx),
        "LEFT JOIN riders ... WHERE riders.rider_id IS NULL")

    # ---------------- inventory_snapshots ----------------
    inv = t["inventory_snapshots"]
    idx = _sample(rng, inv, n=30, mask=inv["closing_qty"] > 0)
    inv.loc[idx, "closing_qty"] = -inv.loc[idx, "closing_qty"]
    log("inventory_snapshots", "negative closing_qty (sign error)", len(idx),
        "closing_qty < 0; opening + received - sold gives the true value")
    t["inventory_snapshots"], n = _duplicate_rows(rng, inv, 0.001)
    log("inventory_snapshots", "exact duplicate rows", n,
        "GROUP BY snapshot_date, store_id, product_id HAVING COUNT(*) > 1")

    return t, issues
