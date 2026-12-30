import re
import json
import time
import random
import hashlib
from PIL import Image
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for
from core.database import get_db, get_settings, get_user_onboarding_status
from core.security import hash_pw, validate_pan, mask_pan, validate_age_18_plus, validate_pin
from core.ai_engine import ai_model, detect_single_face, predict_with_gradcam, extract_face_embedding

onboarding_bp = Blueprint("onboarding", __name__)


@onboarding_bp.route("/onboarding")
def onboarding_page():
    if "username" not in session:
        return redirect(url_for("auth.login_page"))
    status = get_user_onboarding_status(session["username"])
    if status["complete"]:
        return redirect(url_for("admin.home"))

    if not status["details_done"]:
        initial_step = 1
    elif not status["kyc_done"]:
        initial_step = 2
    else:
        initial_step = 3

    return render_template("onboarding.html", username=session["username"], initial_step=initial_step)


@onboarding_bp.route("/api/onboarding/kyc_details", methods=["POST"])
def save_kyc_details():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    data = request.get_json()
    full_name = data.get("full_name", "").strip()
    dob = data.get("dob", "").strip()
    pan = data.get("pan", "").strip().upper()
    city = data.get("city", "").strip()
    tx_pin = data.get("tx_pin", "").strip()
    confirm_pin = data.get("confirm_pin", "").strip()

    if not re.match(r"^[a-zA-Z\s.]{3,60}$", full_name):
        return jsonify({"ok": False, "msg": "Full Name must be 3-60 alphabetic characters."})

    ok_age, age_msg = validate_age_18_plus(dob)
    if not ok_age:
        return jsonify({"ok": False, "msg": age_msg})

    if not validate_pan(pan):
        return jsonify({"ok": False, "msg": "Invalid PAN Card format! Example: ABCDE1234F."})

    if len(city) < 2:
        return jsonify({"ok": False, "msg": "Please enter a valid City / Address."})

    ok_pin, pin_msg = validate_pin(tx_pin)
    if not ok_pin:
        return jsonify({"ok": False, "msg": pin_msg})
    if tx_pin != confirm_pin:
        return jsonify({"ok": False, "msg": "Transaction PIN and Confirm PIN do not match!"})

    pan_hash = hashlib.sha256((pan + "_fraudshield_pan_salt").encode()).hexdigest()

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT username FROM users_v2 WHERE pan_hash=? AND username!=?", (pan_hash, session["username"]))
    if c.fetchone():
        conn.close()
        return jsonify({"ok": False, "msg": "This PAN Card is already linked to another FraudShield account!"})

    c.execute("""
        UPDATE users_v2 SET full_name=?, dob=?, pan_masked=?, pan_hash=?, city=?, tx_pin_hash=?
        WHERE username=?
    """, (full_name, dob, mask_pan(pan), pan_hash, city, hash_pw(tx_pin), session["username"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "msg": "Personal KYC & Security PIN saved!"})


@onboarding_bp.route("/api/onboarding/kyc_face", methods=["POST"])
def verify_kyc_face():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    if ai_model is None:
        return jsonify({"ok": False, "msg": "AI Model not found on server!"}), 500
    if "image" not in request.files:
        return jsonify({"ok": False, "msg": "Please upload or capture your live selfie for KYC."})

    pil_img = Image.open(request.files["image"].stream).convert("RGB")
    face_ok, face_msg = detect_single_face(pil_img)
    if not face_ok:
        return jsonify({"ok": False, "msg": face_msg})

    cfg = get_settings()
    prob_real, _ = predict_with_gradcam(pil_img, generate_cam=False)
    fraud_pct = round((1.0 - prob_real) * 100, 2)
    auth_pct = round(prob_real * 100, 2)

    if fraud_pct >= cfg["cutoff"]:
        return jsonify({
            "ok": False,
            "msg": f"Security Alert: AI Deepfake / Synthetic Face Detected ({fraud_pct}% Fake)! Account KYC Rejected."
        })

    embedding = extract_face_embedding(pil_img)
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        UPDATE users_v2 SET kyc_verified=1, kyc_embedding=? WHERE username=?
    """, (json.dumps(embedding), session["username"]))
    conn.commit()
    conn.close()

    return jsonify({
        "ok": True,
        "auth_pct": auth_pct,
        "fraud_pct": fraud_pct,
        "msg": f"Biometric KYC Verified ({auth_pct}% Genuine Face)! Proceed to Bank Linking."
    })


@onboarding_bp.route("/api/onboarding/send_bank_otp", methods=["POST"])
def onboard_send_bank_otp():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    data = request.get_json()
    bank_name = data.get("bank_name", "").strip()
    holder_name = data.get("holder_name", "").strip()
    account_no = re.sub(r"\D", "", data.get("account_no", ""))
    confirm_acc = re.sub(r"\D", "", data.get("confirm_account_no", ""))
    ifsc_code = data.get("ifsc_code", "").strip().upper()

    if len(bank_name) < 2:
        return jsonify({"ok": False, "msg": "Please select a valid Bank Name."})
    if len(holder_name) < 3:
        return jsonify({"ok": False, "msg": "Enter Account Holder Name (min 3 chars)."})
    if not re.match(r"^\d{9,18}$", account_no):
        return jsonify({"ok": False, "msg": "Account Number must be 9 to 18 digits."})
    if account_no != confirm_acc:
        return jsonify({"ok": False, "msg": "Account Number and Confirm Account Number do not match!"})
    if not re.match(r"^[A-Z]{4}0[A-Z0-9]{6}$", ifsc_code):
        return jsonify({"ok": False, "msg": "Invalid IFSC Code! Format must be like HDFC0001204."})

    otp = str(random.randint(100000, 999999))
    session["onboard_bank_pending"] = {
        "bank_name": bank_name,
        "account_no": account_no,
        "ifsc_code": ifsc_code,
        "otp": otp,
        "expires_at": time.time() + 60,
        "attempts": 0
    }
    return jsonify({
        "ok": True,
        "demo_otp": otp,
        "msg": f"Bank Verification OTP sent for {bank_name} (•••• {account_no[-4:]})"
    })


@onboarding_bp.route("/api/onboarding/verify_bank_otp", methods=["POST"])
def onboard_verify_bank_otp():
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    otp = request.get_json().get("otp", "").strip()
    pending = session.get("onboard_bank_pending")
    if not pending:
        return jsonify({"ok": False, "msg": "OTP session expired. Click Send Bank OTP again."})
    if time.time() > pending.get("expires_at", 0):
        session.pop("onboard_bank_pending", None)
        return jsonify({"ok": False, "msg": "OTP expired (60s limit)! Please request a new OTP."})
    if pending.get("attempts", 0) >= 3:
        session.pop("onboard_bank_pending", None)
        return jsonify({"ok": False, "msg": "Too many wrong attempts! Request a new Bank OTP."})
    if otp != pending["otp"]:
        pending["attempts"] = pending.get("attempts", 0) + 1
        session["onboard_bank_pending"] = pending
        left = 3 - pending["attempts"]
        return jsonify({"ok": False, "msg": f"Invalid OTP! {left} attempt(s) left."})

    conn = get_db()
    c = conn.cursor()
    c.execute("""
        UPDATE users_v2 SET bank_name=?, account_no=?, ifsc_code=?, bank_verified=1 WHERE username=?
    """, (pending["bank_name"], pending["account_no"], pending["ifsc_code"], session["username"]))
    conn.commit()
    conn.close()
    session.pop("onboard_bank_pending", None)
    return jsonify({"ok": True, "redirect": "/", "msg": "Bank Linked! Launching your Dashboard..."})