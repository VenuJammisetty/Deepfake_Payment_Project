import re
import json
import time
import random
import datetime
from PIL import Image
from flask import Blueprint, request, jsonify, session
from core.database import get_db
from core.security import hash_pw, verify_pw, validate_pin
from core.ai_engine import decode_upi_qr

bank_bp = Blueprint("bank", __name__)


@bank_bp.route("/api/account_info")
def account_info():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT bank_name, account_no, ifsc_code, balance, bank_verified, phone, email,
               full_name, pan_masked, kyc_verified, tx_pin_hash, is_frozen, daily_limit
        FROM users_v2 WHERE username=?
    """, (session["username"],))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"ok": False})

    if row[11] and session.get("role") != "admin":
        conn.close()
        session.clear()
        return jsonify({"ok": False, "frozen": True, "redirect": "/login"}), 403

    today_prefix = datetime.datetime.now().strftime("%Y-%m-%d")
    c.execute("""
        SELECT COALESCE(SUM(amount), 0) FROM transactions_v2
        WHERE username=? AND timestamp LIKE ? AND (status LIKE '%Approved%' OR status LIKE '%Held%')
    """, (session["username"], f"{today_prefix}%"))
    today_spent = int(c.fetchone()[0] or 0)

    c.execute("""
        SELECT txn_id, timestamp, recipient, amount, status, deepfake_prob, card_info
        FROM transactions_v2 WHERE username=? ORDER BY timestamp DESC LIMIT 5
    """, (session["username"],))
    recent_rows = c.fetchall()

    c.execute("SELECT id, label, upi_id FROM beneficiaries WHERE username=? ORDER BY id DESC", (session["username"],))
    beneficiaries = [{"id": b[0], "label": b[1], "upi_id": b[2]} for b in c.fetchall()]
    conn.close()

    recent_txns = [
        {
            "txn_id": r[0],
            "timestamp": r[1],
            "recipient": r[2],
            "amount": int(r[3] or 0),
            "status": r[4],
            "deepfake_prob": r[5],
            "card_info": r[6] or ""
        }
        for r in recent_rows
    ]

    return jsonify({
        "ok": True,
        "username": session["username"],
        "bank_name": row[0] or "",
        "account_no": row[1] or "",
        "ifsc_code": row[2] or "",
        "balance": int(row[3] or 0),
        "bank_verified": bool(row[4]),
        "phone": row[5] or "",
        "email": row[6] or "",
        "full_name": row[7] or session["username"],
        "pan_masked": row[8] or "Verified",
        "kyc_verified": bool(row[9]),
        "has_pin": bool(row[10]),
        "is_frozen": bool(row[11]),
        "daily_limit": int(row[12] or 200000),
        "today_spent": today_spent,
        "is_demo": session["username"] in ("venu", "admin"),
        "beneficiaries": beneficiaries,
        "recent_txns": recent_txns
    })


@bank_bp.route("/api/user/insights")
def user_insights():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    uname = session["username"]
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT daily_limit, balance FROM users_v2 WHERE username=?", (uname,))
    u_row = c.fetchone()
    daily_limit = int((u_row[0] if u_row else 200000) or 200000)

    today_prefix = datetime.datetime.now().strftime("%Y-%m-%d")
    c.execute("""
        SELECT COALESCE(SUM(amount), 0) FROM transactions_v2
        WHERE username=? AND timestamp LIKE ? AND (status LIKE '%Approved%' OR status LIKE '%Held%')
    """, (uname, f"{today_prefix}%"))
    today_spent = int(c.fetchone()[0] or 0)

    c.execute("""
        SELECT txn_id, timestamp, recipient, amount, pay_mode, region, deepfake_prob, risk_score, status, risk_breakdown
        FROM transactions_v2 WHERE username=? ORDER BY timestamp DESC
    """, (uname,))
    rows = c.fetchall()
    conn.close()

    transfers = [r for r in rows if "Deposited" not in str(r[8] or "")]
    approved = [r for r in transfers if "Approved" in str(r[8] or "")]
    blocked = [r for r in transfers if any(k in str(r[8] or "") for k in ["Blocked", "Flagged", "Held"])]

    app_amounts = [int(r[3] or 0) for r in approved]
    total_spent = sum(app_amounts)
    avg_transfer = int(total_spent / len(app_amounts)) if app_amounts else 0
    max_transfer = max(app_amounts) if app_amounts else 0
    protected_amt = sum(int(r[3] or 0) for r in blocked)

    mode_vol = {}
    region_vol = {}
    trigger_counts = {}
    for r in transfers:
        amt = int(r[3] or 0)
        mode_raw = str(r[4] or "Other")
        if "Card" in mode_raw:
            mode_short = "Card"
        elif "Biometric Face" in mode_raw:
            mode_short = "Face Pay"
        elif "UPI" in mode_raw or "IMPS" in mode_raw:
            mode_short = "UPI / IMPS"
        else:
            mode_short = mode_raw
        mode_vol[mode_short] = mode_vol.get(mode_short, 0) + amt

        reg = str(r[5] or "India")
        region_vol[reg] = region_vol.get(reg, 0) + amt

        try:
            rb = json.loads(r[9] or "{}")
            for reason in rb.get("reasons", []):
                if "Normal" not in reason:
                    key = reason.split("(")[0].strip()
                    trigger_counts[key] = trigger_counts.get(key, 0) + 1
        except Exception:
            pass

    trend = []
    for r in reversed(transfers[:10]):
        amt = int(r[3] or 0)
        st = str(r[8] or "")
        is_ok = "Approved" in st
        trend.append({
            "label": str(r[0]).replace("TXN-", "#"),
            "approved": amt if is_ok else 0,
            "blocked": 0 if is_ok else amt,
            "risk": float(r[7] or 0)
        })

    insights = []
    if protected_amt > 0:
        insights.append({
            "type": "danger",
            "title": "Blocked Risk Attempts",
            "detail": f"{len(blocked)} flagged transfer(s) blocked/held, protecting ₹{protected_amt:,}."
        })
    if len(app_amounts) >= 2 and app_amounts[0] > max(20000, avg_transfer * 1.5):
        insights.append({
            "type": "warn",
            "title": "Spending Spike Detected",
            "detail": f"Latest transfer (₹{app_amounts[0]:,}) is above your ₹{avg_transfer:,} average."
        })
    if mode_vol:
        top_mode = max(mode_vol, key=mode_vol.get)
        tot_vol = max(1, sum(mode_vol.values()))
        top_pct = round((mode_vol[top_mode] / tot_vol) * 100)
        insights.append({
            "type": "ok",
            "title": "Primary Payment Mode",
            "detail": f"{top_mode} accounts for {top_pct}% of your total transfer volume."
        })
    if trigger_counts:
        top_trig = max(trigger_counts, key=trigger_counts.get)
        insights.append({
            "type": "warn",
            "title": "Frequent Risk Signal",
            "detail": f"Most triggered alert: {top_trig} ({trigger_counts[top_trig]} time(s))."
        })

    limit_pct = min(100, round((today_spent / max(1, daily_limit)) * 100))
    insights.append({
        "type": "warn" if limit_pct >= 80 else "ok",
        "title": "Daily Limit Status",
        "detail": f"₹{today_spent:,} used of ₹{daily_limit:,} today ({limit_pct}%)."
    })

    if not transfers:
        insights = [{
            "type": "ok",
            "title": "No Transfer Activity",
            "detail": "Complete a payment to generate spending and risk insights."
        }]

    return jsonify({
        "ok": True,
        "total_spent": total_spent,
        "avg_transfer": avg_transfer,
        "max_transfer": max_transfer,
        "protected_amt": protected_amt,
        "approved_count": len(approved),
        "blocked_count": len(blocked),
        "mode_vol": mode_vol,
        "region_vol": region_vol,
        "trend": trend,
        "insights": insights
    })


@bank_bp.route("/api/send_bank_otp", methods=["POST"])
def send_bank_otp():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    data = request.get_json()
    bank_name = data.get("bank_name", "").strip()
    account_no = re.sub(r"\D", "", data.get("account_no", ""))
    confirm_acc = re.sub(r"\D", "", data.get("confirm_account_no", ""))
    ifsc_code = data.get("ifsc_code", "").strip().upper()
    holder_name = data.get("holder_name", "").strip()

    if len(bank_name) < 2:
        return jsonify({"ok": False, "msg": "Please select or enter a valid Bank Name."})
    if not re.match(r"^\d{9,18}$", account_no):
        return jsonify({"ok": False, "msg": "Account Number must be between 9 and 18 digits."})
    if account_no != confirm_acc:
        return jsonify({"ok": False, "msg": "Account Number and Confirm Account Number do not match!"})
    if not re.match(r"^[A-Z]{4}0[A-Z0-9]{6}$", ifsc_code):
        return jsonify({"ok": False, "msg": "Invalid IFSC Code! Format must be like HDFC0001204 or SBIN0004821."})
    if len(holder_name) < 3:
        return jsonify({"ok": False, "msg": "Please enter the Account Holder Name (min 3 chars)."})

    otp = str(random.randint(100000, 999999))
    session["bank_pending"] = {
        "bank_name": bank_name,
        "account_no": account_no,
        "ifsc_code": ifsc_code,
        "holder_name": holder_name,
        "otp": otp,
        "expires_at": time.time() + 60,
        "attempts": 0
    }
    return jsonify({
        "ok": True,
        "demo_otp": otp,
        "msg": f"Bank Link OTP sent for {bank_name} (•••• {account_no[-4:]})"
    })


@bank_bp.route("/api/verify_bank_otp", methods=["POST"])
def verify_bank_otp():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    data = request.get_json()
    otp = data.get("otp", "").strip()
    pending = session.get("bank_pending")
    if not pending:
        return jsonify({"ok": False, "msg": "OTP session expired. Click Send Bank OTP again."})
    if time.time() > pending.get("expires_at", 0):
        session.pop("bank_pending", None)
        return jsonify({"ok": False, "msg": "OTP expired! Request a new Bank OTP."})
    if pending.get("attempts", 0) >= 3:
        session.pop("bank_pending", None)
        return jsonify({"ok": False, "msg": "Too many wrong attempts! Request a new Bank OTP."})
    if otp != pending["otp"]:
        pending["attempts"] = pending.get("attempts", 0) + 1
        session["bank_pending"] = pending
        return jsonify({"ok": False, "msg": f"Invalid OTP! {3 - pending['attempts']} attempt(s) remaining."})

    conn = get_db()
    c = conn.cursor()
    c.execute("""
        UPDATE users_v2 SET bank_name=?, account_no=?, ifsc_code=?, bank_verified=1 WHERE username=?
    """, (pending["bank_name"], pending["account_no"], pending["ifsc_code"], session["username"]))
    conn.commit()
    conn.close()
    session.pop("bank_pending", None)
    return jsonify({"ok": True, "msg": "Bank Account Verified & Linked!"})


@bank_bp.route("/api/unlink_bank", methods=["POST"])
def unlink_bank():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users_v2 SET bank_verified=0 WHERE username=?", (session["username"],))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "redirect": "/onboarding"})


@bank_bp.route("/api/deposit_money", methods=["POST"])
def deposit_money():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    data = request.get_json()
    try:
        amt = int(float(data.get("amount", 0)))
    except ValueError:
        return jsonify({"ok": False, "msg": "Enter a valid deposit amount."})

    if amt < 100 or amt > 500000:
        return jsonify({"ok": False, "msg": "Deposit amount must be between ₹100 and ₹5,00,000."})

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT bank_verified, bank_name, account_no, balance FROM users_v2 WHERE username=?", (session["username"],))
    row = c.fetchone()
    if not row or not row[0]:
        conn.close()
        return jsonify({"ok": False, "msg": "Please link & OTP-verify your Bank Account first!"})

    new_bal = int(row[3] or 0) + amt
    c.execute("UPDATE users_v2 SET balance=? WHERE username=?", (new_bal, session["username"]))
    txn_id = f"DEP-{datetime.datetime.now().strftime('%H%M%S')}"
    txn_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    acc_label = f"{row[1]} •••• {str(row[2])[-4:]}"
    c.execute("""
        INSERT INTO transactions_v2 (txn_id, timestamp, username, recipient, amount, pay_mode, region, device, deepfake_prob, risk_score, status, card_info, sender_account)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (txn_id, txn_time, session["username"], "Self Account Top-Up", amt, "Bank Deposit", "India", "Verified Bank Link", 0.0, 0.0, "Deposited (+)", "Self Deposit", acc_label))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "balance": new_bal, "msg": f"₹{amt:,} added successfully to {acc_label}!"})


@bank_bp.route("/api/user/change_pin", methods=["POST"])
def change_pin():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    data = request.get_json() or {}
    cur_pin = data.get("current_pin", "").strip()
    new_pin = data.get("new_pin", "").strip()
    conf_pin = data.get("confirm_pin", "").strip()

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT tx_pin_hash FROM users_v2 WHERE username=?", (session["username"],))
    row = c.fetchone()
    if not row or not verify_pw(cur_pin, row[0]):
        conn.close()
        return jsonify({"ok": False, "msg": "Current 4-Digit PIN is incorrect!"})

    ok_pin, pin_msg = validate_pin(new_pin)
    if not ok_pin:
        conn.close()
        return jsonify({"ok": False, "msg": pin_msg})
    if new_pin != conf_pin:
        conn.close()
        return jsonify({"ok": False, "msg": "New PIN and Confirm PIN do not match!"})

    c.execute("UPDATE users_v2 SET tx_pin_hash=? WHERE username=?", (hash_pw(new_pin), session["username"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "msg": "4-Digit Security PIN updated successfully!"})


@bank_bp.route("/api/user/daily_limit", methods=["POST"])
def set_daily_limit():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    data = request.get_json() or {}
    try:
        limit_val = int(float(data.get("daily_limit", 0)))
    except ValueError:
        return jsonify({"ok": False, "msg": "Enter a valid daily limit amount."})

    if limit_val < 5000 or limit_val > 500000:
        return jsonify({"ok": False, "msg": "Daily spending limit must be between ₹5,000 and ₹5,00,000."})

    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users_v2 SET daily_limit=? WHERE username=?", (limit_val, session["username"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "daily_limit": limit_val, "msg": f"Daily spending limit updated to ₹{limit_val:,}!"})


@bank_bp.route("/api/user/panic_freeze", methods=["POST"])
def panic_freeze():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    if session.get("role") == "admin":
        return jsonify({"ok": False, "msg": "Admin account cannot be self-frozen!"})
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users_v2 SET is_frozen=1 WHERE username=?", (session["username"],))
    conn.commit()
    conn.close()
    session.clear()
    return jsonify({"ok": True, "redirect": "/login", "msg": "Emergency Panic Freeze Activated!"})


@bank_bp.route("/api/beneficiaries", methods=["POST"])
def add_beneficiary():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    data = request.get_json() or {}
    label = data.get("label", "").strip()
    upi_id = data.get("upi_id", "").strip()

    if len(label) < 2 or len(label) > 25:
        return jsonify({"ok": False, "msg": "Contact name must be 2-25 characters."})
    if not re.match(r"^[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}$", upi_id):
        return jsonify({"ok": False, "msg": "Invalid UPI ID format (e.g., friend@okaxis)."})

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id FROM beneficiaries WHERE username=? AND upi_id=?", (session["username"], upi_id))
    if c.fetchone():
        conn.close()
        return jsonify({"ok": False, "msg": "This UPI ID is already in your Trusted Contacts!"})

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("INSERT INTO beneficiaries (username, label, upi_id, created_at) VALUES (?, ?, ?, ?)", (session["username"], label, upi_id, now_str))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "msg": f"Saved '{label}' ({upi_id}) to Trusted Contacts!"})


@bank_bp.route("/api/beneficiaries/<int:bid>", methods=["DELETE"])
def delete_beneficiary(bid):
    if "username" not in session:
        return jsonify({"ok": False}), 401
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM beneficiaries WHERE id=? AND username=?", (bid, session["username"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@bank_bp.route("/api/qr/scan", methods=["POST"])
def scan_qr_code():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    if "image" not in request.files:
        return jsonify({"ok": False, "msg": "Please select a UPI QR image file."})
    pil_img = Image.open(request.files["image"].stream).convert("RGB")
    return jsonify(decode_upi_qr(pil_img))