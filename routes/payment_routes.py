import re
import json
import time
import random
import datetime
from PIL import Image
from flask import Blueprint, request, jsonify, session
from core.database import get_db, get_settings
from core.security import luhn_check, get_card_brand, verify_pw
from core.ai_engine import ai_model, detect_single_face, check_webcam_liveness, predict_with_gradcam
from core.fraud_rules import evaluate_behavioral_risk, predict_prepayment_risk

payment_bp = Blueprint("payment", __name__)


@payment_bp.route("/api/predict_risk", methods=["POST"])
def api_predict_risk():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    data = request.get_json() or {}
    recipient = str(data.get("recipient", "")).strip()
    region = str(data.get("region", "")).strip() or "India"
    try:
        amount = int(float(data.get("amount") or 0))
    except ValueError:
        amount = 0

    conn = get_db()
    res = predict_prepayment_risk(session["username"], recipient, amount, region, conn)
    conn.close()
    return jsonify({"ok": True, **res})


@payment_bp.route("/api/verify", methods=["POST"])
def api_verify():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    if ai_model is None:
        return jsonify({"ok": False, "msg": "best_discriminator.pth not found!"}), 500

    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT bank_verified, bank_name, account_no, ifsc_code, balance, tx_pin_hash, is_frozen, daily_limit
        FROM users_v2 WHERE username=?
    """, (session["username"],))
    u_row = c.fetchone()
    if not u_row or not u_row[0]:
        conn.close()
        return jsonify({"ok": False, "msg": "Bank Account not linked! Please complete onboarding first."})

    if u_row[6] and session.get("role") != "admin":
        conn.close()
        session.clear()
        return jsonify({"ok": False, "msg": "Account Frozen! Contact Security Admin to unfreeze."}), 403

    lock_until = session.get("pin_locked_until", 0)
    if time.time() < lock_until:
        wait_sec = int(lock_until - time.time()) + 1
        conn.close()
        return jsonify({"ok": False, "msg": f"Security Lock: Too many wrong PIN attempts! Try again in {wait_sec}s."})

    tx_pin = request.form.get("tx_pin", "").strip()
    if not re.match(r"^\d{4}$", tx_pin):
        conn.close()
        return jsonify({"ok": False, "msg": "Please enter your 4-Digit Security Transaction PIN."})

    if not verify_pw(tx_pin, u_row[5]):
        attempts = session.get("pin_attempts", 0) + 1
        if attempts >= 3:
            session["pin_locked_until"] = time.time() + 60
            session["pin_attempts"] = 0
            conn.close()
            return jsonify({"ok": False, "msg": "3 Wrong PIN Attempts! Payments locked for 60 seconds for your security."})
        session["pin_attempts"] = attempts
        conn.close()
        return jsonify({"ok": False, "msg": f"Incorrect 4-Digit Security PIN! {3 - attempts} attempt(s) remaining."})

    session["pin_attempts"] = 0

    sender_bank, sender_acc, sender_ifsc = u_row[1], str(u_row[2]), u_row[3]
    current_balance = int(u_row[4] or 0)
    daily_limit = int(u_row[7] or 200000)

    recipient = request.form.get("recipient", "").strip()
    amount_raw = request.form.get("amount", "0").strip()
    region = request.form.get("region", "India")
    pay_mode = request.form.get("pay_mode", "IMPS / UPI Instant Transfer")
    card_number = re.sub(r"\D", "", request.form.get("card_number", ""))
    card_expiry = request.form.get("card_expiry", "").strip()
    card_cvv = request.form.get("card_cvv", "").strip()
    liveness_challenge = request.form.get("liveness_challenge", "blink").strip()

    try:
        amount = int(float(amount_raw))
    except ValueError:
        conn.close()
        return jsonify({"ok": False, "msg": "Enter a valid transaction amount."})

    if amount < 10 or amount > 500000:
        conn.close()
        return jsonify({"ok": False, "msg": "Transaction amount must be between ₹10 and ₹5,00,000."})

    if amount > current_balance:
        conn.close()
        return jsonify({"ok": False, "msg": f"Insufficient Balance in {sender_bank} (•••• {sender_acc[-4:]})! Available: ₹{current_balance:,}."})

    today_prefix = datetime.datetime.now().strftime("%Y-%m-%d")
    c.execute("""
        SELECT COALESCE(SUM(amount), 0) FROM transactions_v2
        WHERE username=? AND timestamp LIKE ? AND (status LIKE '%Approved%' OR status LIKE '%Held%')
    """, (session["username"], f"{today_prefix}%"))
    today_spent = int(c.fetchone()[0] or 0)
    if today_spent + amount > daily_limit:
        rem = max(0, daily_limit - today_spent)
        conn.close()
        return jsonify({"ok": False, "msg": f"Daily Limit Exceeded! Your limit is ₹{daily_limit:,} (Used today: ₹{today_spent:,}, Remaining: ₹{rem:,})."})

    card_info = "UPI / Bank"
    if "Card" in pay_mode:
        if not luhn_check(card_number):
            conn.close()
            return jsonify({"ok": False, "msg": "Invalid Card Number! Failed Luhn checksum validation."})
        if not re.match(r"^(0[1-9]|1[0-2])/\d{2}$", card_expiry):
            conn.close()
            return jsonify({"ok": False, "msg": "Invalid Expiry Date! Use MM/YY format."})
        mm, yy = map(int, card_expiry.split("/"))
        now = datetime.datetime.now()
        if (2000 + yy, mm) < (now.year, now.month):
            conn.close()
            return jsonify({"ok": False, "msg": "Card has expired! Please use an active card."})
        if not re.match(r"^\d{3}$", card_cvv):
            conn.close()
            return jsonify({"ok": False, "msg": "Invalid CVV! Must be 3 digits."})
        brand = get_card_brand(card_number)
        card_info = f"{brand} •••• {card_number[-4:]}"
        if len(recipient) < 3:
            conn.close()
            return jsonify({"ok": False, "msg": "Enter valid Merchant / Cardholder Name."})
    else:
        if not re.match(r"^[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}$", recipient):
            conn.close()
            return jsonify({"ok": False, "msg": "Invalid Recipient UPI ID! Format must be like name@okaxis."})
        card_info = "UPI Verified"

    if "image" not in request.files:
        conn.close()
        return jsonify({"ok": False, "msg": "Please upload or capture a biometric face image."})

    pil_img = Image.open(request.files["image"].stream).convert("RGB")
    face_ok, face_msg = detect_single_face(pil_img)
    if not face_ok:
        conn.close()
        return jsonify({"ok": False, "msg": face_msg})

    liveness_status = "Static Upload Mode"
    if "liveness_frame2" in request.files:
        pil_img2 = Image.open(request.files["liveness_frame2"].stream).convert("RGB")
        live_ok, live_msg, _ = check_webcam_liveness(pil_img, pil_img2, challenge=liveness_challenge)
        if not live_ok:
            conn.close()
            return jsonify({"ok": False, "msg": live_msg})
        liveness_status = live_msg

    cfg = get_settings()
    device_info = "Chrome Desktop (103.21.58.12)"

    prob_real, heatmap_b64 = predict_with_gradcam(pil_img, cfg["gradcam_enabled"])
    prob_fake = 1.0 - prob_real
    fraud_pct = round(prob_fake * 100, 2)
    auth_pct = round(prob_real * 100, 2)

    risk_info = evaluate_behavioral_risk(session["username"], recipient, amount, region, fraud_pct, conn)
    risk_score = risk_info["total_risk"]

    txn_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    txn_id = f"TXN-{datetime.datetime.now().strftime('%H%M%S')}"
    sender_label = f"{sender_bank} •••• {sender_acc[-4:]}"

    demo_otp = None
    new_balance = current_balance
    if fraud_pct >= cfg["cutoff"]:
        verdict = "blocked"
        status = "Blocked (Deepfake)" if cfg["auto_freeze"] else "Flagged (Review)"
        require_otp = False
    elif risk_info["blacklist_risk"] >= 25 and cfg["auto_freeze"]:
        verdict = "blocked"
        status = "Blocked (Blacklisted Payee)"
        require_otp = False
    elif risk_info.get("scam_risk", 0) >= 25 and cfg["auto_freeze"]:
        verdict = "blocked"
        status = "Blocked (Scam Pattern)"
        require_otp = False
    elif cfg["otp_enabled"] and (amount >= 50000 or risk_score >= 30):
        verdict = "otp_required"
        status = "Held (OTP Verification)"
        require_otp = True
        demo_otp = str(random.randint(100000, 999999))
        session["pay_otp"] = {
            "txn_id": txn_id,
            "otp": demo_otp,
            "amount": amount,
            "expires_at": time.time() + 60,
            "attempts": 0
        }
    else:
        verdict = "approved"
        status = "Approved (Safe)"
        require_otp = False
        new_balance = current_balance - amount
        c.execute("UPDATE users_v2 SET balance=? WHERE username=?", (new_balance, session["username"]))

    c.execute("""
        INSERT INTO transactions_v2 (txn_id, timestamp, username, recipient, amount, pay_mode, region, device, deepfake_prob, risk_score, status, card_info, sender_account, risk_breakdown)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (txn_id, txn_time, session["username"], recipient, amount, pay_mode, region, device_info, fraud_pct, risk_score, status, card_info, sender_label, json.dumps(risk_info)))
    conn.commit()
    conn.close()

    return jsonify({
        "ok": True,
        "txn_id": txn_id,
        "time": txn_time,
        "sender_account": sender_label,
        "new_balance": new_balance,
        "recipient": recipient,
        "amount": amount,
        "region": region,
        "pay_mode": pay_mode,
        "card_info": card_info,
        "device": device_info,
        "verdict": verdict,
        "require_otp": require_otp,
        "demo_otp": demo_otp,
        "prediction": "REAL FACE" if fraud_pct < cfg["cutoff"] else "AI DEEPFAKE",
        "auth_pct": auth_pct,
        "fraud_pct": fraud_pct,
        "risk_score": risk_score,
        "risk_breakdown": risk_info,
        "liveness_status": liveness_status,
        "status": status,
        "heatmap": heatmap_b64
    })


@payment_bp.route("/api/verify_otp", methods=["POST"])
def api_verify_otp():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    data = request.get_json()
    txn_id = data.get("txn_id")
    otp = data.get("otp", "").strip()
    pending = session.get("pay_otp")
    if not pending or pending["txn_id"] != txn_id:
        return jsonify({"ok": False, "msg": "OTP session expired. Please initiate payment again."})
    if time.time() > pending.get("expires_at", 0):
        session.pop("pay_otp", None)
        return jsonify({"ok": False, "msg": "OTP expired (60s limit)! Click Resend OTP."})
    if pending.get("attempts", 0) >= 3:
        session.pop("pay_otp", None)
        return jsonify({"ok": False, "msg": "Too many wrong OTP attempts! Click Resend OTP."})
    if otp != pending["otp"]:
        pending["attempts"] = pending.get("attempts", 0) + 1
        session["pay_otp"] = pending
        return jsonify({"ok": False, "msg": f"Invalid OTP! {3 - pending['attempts']} attempt(s) remaining."})

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT balance FROM users_v2 WHERE username=?", (session["username"],))
    bal = c.fetchone()[0]
    amt = pending["amount"]
    if amt > bal:
        conn.close()
        return jsonify({"ok": False, "msg": "Insufficient Balance!"})
    new_bal = bal - amt
    c.execute("UPDATE users_v2 SET balance=? WHERE username=?", (new_bal, session["username"]))
    c.execute("UPDATE transactions_v2 SET status=? WHERE txn_id=?", ("Approved (Face + OTP)", txn_id))
    conn.commit()
    conn.close()
    session.pop("pay_otp", None)
    return jsonify({"ok": True, "new_balance": new_bal, "msg": f"OTP Verified! Transaction {txn_id} Approved & Debited."})


@payment_bp.route("/api/resend_pay_otp", methods=["POST"])
def resend_pay_otp():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    data = request.get_json()
    txn_id = data.get("txn_id")
    pending = session.get("pay_otp") or {}
    new_otp = str(random.randint(100000, 999999))
    session["pay_otp"] = {
        "txn_id": txn_id,
        "otp": new_otp,
        "amount": pending.get("amount", 0),
        "expires_at": time.time() + 60,
        "attempts": 0
    }
    return jsonify({"ok": True, "demo_otp": new_otp})