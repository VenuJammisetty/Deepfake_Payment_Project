import datetime
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

BLACKLISTED_UPIS = {
    "fast.crypto@ybl",
    "unknown.pay@axl",
    "crypto.vault@upi",
    "scam.pay@okicici",
    "fraud.test@ybl",
    "dark.wallet@upi"
}

_UPI_SAMPLES = [
    # Legitimate handles (0)
    ("merchant.store@okaxis", 0), ("amazon.pay@icici", 0), ("flipkart@axis", 0),
    ("swiggy.food@ybl", 0), ("zomato@hdfcbank", 0), ("rahul.sharma@oksbi", 0),
    ("priya.reddy@okicici", 0), ("apollo.pharmacy@ybl", 0), ("dmart.retail@okaxis", 0),
    ("uber.rides@paytm", 0), ("bookmyshow@icici", 0), ("kiran.kumar@okhdfcbank", 0),
    ("cafe.coffee@ybl", 0), ("fresh.mart@oksbi", 0), ("airtel.bill@axl", 0),
    ("jio.fiber@okicici", 0), ("metro.card@paytm", 0), ("suresh.rao@ybl", 0),
    ("deepak.verma@okaxis", 0), ("anitha.nair@oksbi", 0), ("bigbasket@icici", 0),

    # Scam / Phishing / Suspicious handles (1)
    ("kyc.update@ybl", 1), ("bank.kyc.verify@okaxis", 1), ("refund.helpdesk@okicici", 1),
    ("lottery.prize@upi", 1), ("claim.reward@axl", 1), ("win.cashback@ybl", 1),
    ("urgent.support@upi", 1), ("fast.crypto@ybl", 1), ("dark.wallet@upi", 1),
    ("scam.pay@okicici", 1), ("fraud.test@ybl", 1), ("crypto.vault@upi", 1),
    ("unknown.pay@axl", 1), ("free.bonus.claim@ybl", 1), ("customer.refund.desk@okaxis", 1),
    ("verify.account.now@upi", 1), ("pan.link.urgent@ybl", 1), ("jackpot.winner@axl", 1),
    ("temp.wallet.99@upi", 1), ("double.money@ybl", 1), ("gift.voucher.claim@okicici", 1),
]

_upi_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True)
_X_upi = _upi_vec.fit_transform([u for u, _ in _UPI_SAMPLES])
_upi_clf = LogisticRegression(C=5.0, max_iter=500)
_upi_clf.fit(_X_upi, [lbl for _, lbl in _UPI_SAMPLES])


def score_upi_scam_nlp(recipient):
    rec = (recipient or "").strip().lower()
    if not rec:
        return 0.0, False
    if rec in BLACKLISTED_UPIS or "scam" in rec or "fraud" in rec:
        return 96.0, True
    prob = float(_upi_clf.predict_proba(_upi_vec.transform([rec]))[0][1]) * 100.0
    prob = round(prob, 1)
    return prob, prob >= 62.0


def _collect_context_signals(username, recipient, amount, region, conn):
    c = conn.cursor()
    c.execute("""
        SELECT timestamp, region, amount, status FROM transactions_v2
        WHERE username=? AND status NOT LIKE '%Deposited%'
        ORDER BY timestamp DESC LIMIT 15
    """, (username,))
    recent = c.fetchall()

    now = datetime.datetime.now()
    velocity_count = 0
    travel_risk = 0
    reasons = []

    approved_amounts = []
    for idx, (ts_str, prev_reg, prev_amt, prev_status) in enumerate(recent):
        if "Approved" in str(prev_status or "") and prev_amt:
            approved_amounts.append(int(prev_amt))
        try:
            prev_dt = datetime.datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
            diff_sec = (now - prev_dt).total_seconds()
            if 0 <= diff_sec <= 120:
                velocity_count += 1
            if idx == 0 and 0 <= diff_sec <= 600 and prev_reg and region and prev_reg != region:
                travel_risk = 25
                reasons.append(f"Impossible Travel ({prev_reg} -> {region} in {int(diff_sec // 60) + 1}m)")
        except Exception:
            pass

    velocity_risk = 20 if velocity_count >= 2 else 0
    if velocity_risk:
        reasons.append(f"Velocity Burst ({velocity_count + 1} txns in 2m)")

    scam_prob, is_scam_nlp = score_upi_scam_nlp(recipient)
    rec_lower = (recipient or "").strip().lower()
    blacklist_risk = 25 if (rec_lower in BLACKLISTED_UPIS or "scam" in rec_lower or "fraud" in rec_lower) else 0
    scam_risk = 25 if (is_scam_nlp and blacklist_risk == 0) else (10 if scam_prob >= 45 else 0)

    if blacklist_risk:
        reasons.append(f"Blacklisted Payee ({recipient})")
    elif is_scam_nlp:
        reasons.append(f"Scam UPI Pattern ({scam_prob}% NLP risk)")

    history_anomaly = 0
    if len(approved_amounts) >= 2 and amount > 0:
        avg_amt = sum(approved_amounts) / len(approved_amounts)
        if avg_amt > 0 and amount > max(25000, avg_amt * 2.5):
            history_anomaly = 15
            reasons.append(f"Unusual Amount vs History (Avg ₹{int(avg_amt):,})")

    amount_risk = (15 if amount > 50000 else 0) + (15 if amount > 150000 else 0)
    if amount_risk:
        reasons.append(f"High-Value Transfer (₹{amount:,})")

    geo_risk = 10 if region == "Others" else 0
    if geo_risk:
        reasons.append("Cross-Border Region (Others)")

    return {
        "velocity_risk": velocity_risk,
        "travel_risk": travel_risk,
        "blacklist_risk": blacklist_risk,
        "scam_risk": scam_risk,
        "scam_prob": scam_prob,
        "history_anomaly": history_anomaly,
        "amount_risk": amount_risk,
        "geo_risk": geo_risk,
        "reasons": reasons
    }


def predict_prepayment_risk(username, recipient, amount, region, conn):
    sig = _collect_context_signals(username, recipient, amount, region, conn)
    raw_score = (
        sig["velocity_risk"]
        + sig["travel_risk"]
        + sig["blacklist_risk"]
        + sig["scam_risk"]
        + sig["history_anomaly"]
        + sig["amount_risk"]
        + sig["geo_risk"]
    )
    risk_pct = min(99.0, round(float(raw_score), 1))

    if risk_pct >= 50 or sig["blacklist_risk"] >= 25 or sig["scam_risk"] >= 25:
        level = "HIGH"
    elif risk_pct >= 20 or amount >= 50000:
        level = "MEDIUM"
    else:
        level = "LOW"

    reasons = sig["reasons"] if sig["reasons"] else ["Normal Pattern"]
    return {
        "risk_pct": risk_pct,
        "risk_level": level,
        "scam_prob": sig["scam_prob"],
        "otp_likely": bool(amount >= 50000 or risk_pct >= 30),
        "reasons": reasons
    }


def evaluate_behavioral_risk(username, recipient, amount, region, fraud_pct, conn):
    sig = _collect_context_signals(username, recipient, amount, region, conn)
    ai_component = round(0.80 * fraud_pct, 2)
    total_risk = min(
        100.0,
        round(
            ai_component
            + sig["amount_risk"]
            + sig["geo_risk"]
            + sig["velocity_risk"]
            + sig["travel_risk"]
            + sig["blacklist_risk"]
            + sig["scam_risk"]
            + sig["history_anomaly"],
            2
        )
    )
    reasons = sig["reasons"] if sig["reasons"] else ["Normal Behavioral Pattern"]

    return {
        "total_risk": total_risk,
        "ai_component": ai_component,
        "amount_risk": sig["amount_risk"],
        "geo_risk": sig["geo_risk"],
        "velocity_risk": sig["velocity_risk"],
        "travel_risk": sig["travel_risk"],
        "blacklist_risk": sig["blacklist_risk"],
        "scam_risk": sig["scam_risk"],
        "scam_prob": sig["scam_prob"],
        "history_anomaly": sig["history_anomaly"],
        "reasons": reasons
    }