import re
import time
import random
import sqlite3
import datetime
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for
from core.database import get_db, get_user_onboarding_status
from core.security import hash_pw, verify_pw

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/api/send_reg_otp", methods=["POST"])
def send_reg_otp():
    data = request.get_json()
    username = data.get("username", "").strip()
    email = data.get("email", "").strip()
    phone = data.get("phone", "").strip()
    password = data.get("password", "").strip()

    if not re.match(r"^[a-zA-Z0-9_]{3,20}$", username):
        return jsonify({"ok": False, "msg": "Username must be 3-20 letters/numbers (no spaces)."})
    if not re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", email):
        return jsonify({"ok": False, "msg": "Please enter a valid Email ID (e.g., name@gmail.com)."})
    if not re.match(r"^[6-9]\d{9}$", phone):
        return jsonify({"ok": False, "msg": "Please enter a valid 10-digit Indian mobile number."})
    if len(password) < 6:
        return jsonify({"ok": False, "msg": "Password must be at least 6 characters long."})

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id FROM users_v2 WHERE username=? OR email=?", (username, email))
    if c.fetchone():
        conn.close()
        return jsonify({"ok": False, "msg": "Username or Email already registered!"})
    conn.close()

    otp = str(random.randint(100000, 999999))
    session["reg_pending"] = {
        "username": username,
        "email": email,
        "phone": phone,
        "password": password,
        "otp": otp,
        "expires_at": time.time() + 120,
        "attempts": 0
    }
    return jsonify({"ok": True, "demo_otp": otp, "msg": f"OTP sent to +91-{phone[:2]}******{phone[-2:]} and {email} (valid 2 mins)"})


@auth_bp.route("/api/forgot_send_otp", methods=["POST"])
def forgot_send_otp():
    data = request.get_json()
    identifier = data.get("identifier", "").strip()
    if not identifier:
        return jsonify({"ok": False, "msg": "Please enter your registered Username or Email."})

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT username, email, phone FROM users_v2 WHERE username=? OR email=?", (identifier, identifier))
    row = c.fetchone()
    conn.close()

    if not row:
        return jsonify({"ok": False, "msg": "No account found with that Username or Email!"})

    uname, email, phone = row[0], row[1] or "", row[2] or ""
    if "@" in email:
        name_part, dom_part = email.split("@", 1)
        masked_email = f"{name_part[:2]}***@{dom_part}"
    else:
        masked_email = "registered email"
    masked_phone = f"+91-{phone[:2]}******{phone[-2:]}" if len(phone) >= 4 else "registered mobile"

    otp = str(random.randint(100000, 999999))
    session["forgot_pending"] = {
        "username": uname,
        "otp": otp,
        "expires_at": time.time() + 120,
        "attempts": 0
    }
    return jsonify({
        "ok": True,
        "demo_otp": otp,
        "msg": f"Password Reset OTP sent to {masked_phone} and {masked_email} (valid 2 mins)"
    })


@auth_bp.route("/api/forgot_reset_password", methods=["POST"])
def forgot_reset_password():
    data = request.get_json()
    otp = data.get("otp", "").strip()
    new_pw = data.get("new_password", "").strip()
    confirm_pw = data.get("confirm_password", "").strip()

    pending = session.get("forgot_pending")
    if not pending:
        return jsonify({"ok": False, "msg": "Reset OTP session expired. Please request a new OTP."})
    if time.time() > pending.get("expires_at", 0):
        session.pop("forgot_pending", None)
        return jsonify({"ok": False, "msg": "OTP expired! Please request a new Reset OTP."})
    if pending.get("attempts", 0) >= 3:
        session.pop("forgot_pending", None)
        return jsonify({"ok": False, "msg": "Too many wrong OTP attempts! Request a new Reset OTP."})
    if otp != pending["otp"]:
        pending["attempts"] = pending.get("attempts", 0) + 1
        session["forgot_pending"] = pending
        left = 3 - pending["attempts"]
        return jsonify({"ok": False, "msg": f"Invalid OTP! {left} attempt(s) remaining."})

    if len(new_pw) < 6:
        return jsonify({"ok": False, "msg": "New password must be at least 6 characters long."})
    if new_pw != confirm_pw:
        return jsonify({"ok": False, "msg": "New Password and Confirm Password do not match!"})

    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users_v2 SET password=? WHERE username=?", (hash_pw(new_pw), pending["username"]))
    conn.commit()
    conn.close()

    uname = pending["username"]
    session.pop("forgot_pending", None)
    return jsonify({
        "ok": True,
        "username": uname,
        "msg": f"Password reset successful for '{uname}'! Sign In with your new password."
    })


@auth_bp.route("/login", methods=["GET", "POST"])
def login_page():
    if request.method == "GET":
        if "username" in session:
            status = get_user_onboarding_status(session["username"])
            return redirect(url_for("admin.home") if status["complete"] else url_for("onboarding.onboarding_page"))
        return render_template("login.html")

    data = request.get_json()
    action = data.get("action")

    if action == "verify_reg_otp":
        otp = data.get("otp", "").strip()
        pending = session.get("reg_pending")
        if not pending:
            return jsonify({"ok": False, "msg": "OTP session expired. Click Send OTP again."})
        if time.time() > pending.get("expires_at", 0):
            session.pop("reg_pending", None)
            return jsonify({"ok": False, "msg": "OTP expired! Please request a new OTP."})
        if pending.get("attempts", 0) >= 3:
            session.pop("reg_pending", None)
            return jsonify({"ok": False, "msg": "Too many wrong OTP attempts! Please request a new OTP."})
        if otp != pending["otp"]:
            pending["attempts"] = pending.get("attempts", 0) + 1
            session["reg_pending"] = pending
            left = 3 - pending["attempts"]
            return jsonify({"ok": False, "msg": f"Invalid OTP! {left} attempt(s) remaining."})

        conn = get_db()
        c = conn.cursor()
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            c.execute(
                "INSERT INTO users_v2 (username, email, phone, password, role, created_at, bank_name, account_no, ifsc_code, balance, bank_verified, kyc_verified) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (pending["username"], pending["email"], pending["phone"], hash_pw(pending["password"]), "user", now_str, "", "", "", 0, 0, 0)
            )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.close()
            return jsonify({"ok": False, "msg": "Account already exists."})
        conn.close()

        session["username"] = pending["username"]
        session["role"] = "user"
        session.pop("reg_pending", None)
        return jsonify({
            "ok": True,
            "redirect": "/onboarding",
            "msg": "Account Created! Redirecting to Security Onboarding..."
        })

    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    if not username or not password:
        return jsonify({"ok": False, "msg": "Please enter both Username and Password."})

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT username, role, password, is_frozen FROM users_v2 WHERE username=? OR email=?", (username, username))
    row = c.fetchone()

    if row and verify_pw(password, row[2]):
        if row[3] and row[1] != "admin":
            conn.close()
            return jsonify({"ok": False, "msg": "Account Frozen! Locked by Security Admin or Panic Freeze. Contact Admin to unfreeze."})

        if len(row[2]) == 64:
            c.execute("UPDATE users_v2 SET password=? WHERE username=?", (hash_pw(password), row[0]))
            conn.commit()
        conn.close()

        session["username"] = row[0]
        session["role"] = row[1]
        status = get_user_onboarding_status(row[0])
        return jsonify({"ok": True, "redirect": "/" if status["complete"] else "/onboarding"})

    conn.close()
    return jsonify({"ok": False, "msg": "Invalid Username/Email or Password"})


@auth_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login_page"))