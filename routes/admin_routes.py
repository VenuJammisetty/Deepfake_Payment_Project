import random
import datetime
import pandas as pd
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, send_from_directory, Response, current_app
from core.database import get_db, get_settings, get_user_onboarding_status
from core.chatbot_engine import process_assistant_query, generate_txn_ai_report

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/")
def home():
    if "username" not in session:
        return redirect(url_for("auth.login_page"))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT is_frozen, role FROM users_v2 WHERE username=?", (session["username"],))
    r = c.fetchone()
    conn.close()
    if r and r[0] and r[1] != "admin":
        session.clear()
        return redirect(url_for("auth.login_page"))

    status = get_user_onboarding_status(session["username"])
    if not status["complete"]:
        return redirect(url_for("onboarding.onboarding_page"))
    return render_template("index.html", username=session["username"], role=session["role"])


@admin_bp.route("/api/dashboard")
def api_dashboard():
    if "username" not in session:
        return jsonify({"ok": False}), 401

    is_admin = session["role"] == "admin"
    conn = get_db()
    if is_admin:
        df = pd.read_sql_query("SELECT * FROM transactions_v2 ORDER BY timestamp DESC", conn)
        users_df = pd.read_sql_query("""
            SELECT username, full_name, email, phone, role, created_at, bank_name, account_no,
                   balance, bank_verified, kyc_verified, is_frozen, daily_limit
            FROM users_v2 ORDER BY id DESC
        """, conn)
    else:
        df = pd.read_sql_query("SELECT * FROM transactions_v2 WHERE username=? ORDER BY timestamp DESC", conn, params=(session["username"],))
        users_df = pd.DataFrame()
    conn.close()

    transfer_df = df[~df["status"].str.contains("Deposited")] if len(df) > 0 else df
    total = len(transfer_df)
    blocked_df = transfer_df[transfer_df["status"].str.contains("Blocked|Flagged|Held")] if total > 0 else transfer_df
    approved_df = transfer_df[transfer_df["status"].str.contains("Approved")] if total > 0 else transfer_df
    saved_amt = int(blocked_df["amount"].sum()) if len(blocked_df) > 0 else 0
    approved_amt = int(approved_df["amount"].sum()) if len(approved_df) > 0 else 0

    users_summary = []
    new_today = 0
    active_users = 0
    suspended_users = 0
    today_prefix = datetime.datetime.now().strftime("%Y-%m-%d")

    if is_admin and not users_df.empty:
        for _, u in users_df.iterrows():
            uname = u["username"]
            is_new = str(u["created_at"] or "").startswith(today_prefix)
            if is_new:
                new_today += 1
            is_frz = bool(u["is_frozen"])
            if is_frz:
                suspended_users += 1
            else:
                active_users += 1

            udf = transfer_df[transfer_df["username"] == uname] if total > 0 else pd.DataFrame()
            u_app_df = udf[udf["status"].str.contains("Approved")] if not udf.empty else pd.DataFrame()
            u_blk_df = udf[udf["status"].str.contains("Blocked|Flagged|Held")] if not udf.empty else pd.DataFrame()
            u_app = int(u_app_df["amount"].sum()) if not u_app_df.empty else 0
            u_blk = int(u_blk_df["amount"].sum()) if not u_blk_df.empty else 0

            acc_str = str(u["account_no"] or "")
            bank_label = f"{u['bank_name']} •••• {acc_str[-4:]}" if u["bank_verified"] and acc_str else "Not Linked"
            users_summary.append({
                "username": uname,
                "full_name": u["full_name"] or uname,
                "email": u["email"] or "-",
                "phone": u["phone"] or "-",
                "role": u["role"],
                "created_at": u["created_at"] or "-",
                "is_new_today": is_new,
                "kyc_verified": bool(u["kyc_verified"]),
                "bank_acc": bank_label,
                "balance": int(u["balance"] or 0),
                "is_frozen": is_frz,
                "daily_limit": int(u["daily_limit"] or 200000),
                "txn_count": int(len(udf)),
                "success_count": int(len(u_app_df)),
                "failed_count": int(len(u_blk_df)),
                "approved_amt": u_app,
                "blocked_amt": u_blk
            })

    return jsonify({
        "is_admin": is_admin,
        "total": total,
        "approved": len(approved_df),
        "blocked": len(blocked_df),
        "approved_amt": approved_amt,
        "saved_amt": saved_amt,
        "total_users": len(users_df) if is_admin else 1,
        "new_users_today": new_today,
        "active_users": active_users,
        "suspended_users": suspended_users,
        "users_summary": users_summary,
        "rows": df.to_dict(orient="records")
    })


@admin_bp.route("/api/alerts")
def api_alerts():
    if "username" not in session:
        return jsonify({"ok": False, "alerts": []}), 401
    conn = get_db()
    c = conn.cursor()
    if session.get("role") == "admin":
        c.execute("""
            SELECT txn_id, timestamp, username, recipient, amount, deepfake_prob, status
            FROM transactions_v2
            WHERE status LIKE '%Blocked%' OR status LIKE '%Flagged%' OR status LIKE '%Held%'
            ORDER BY timestamp DESC LIMIT 10
        """)
    else:
        c.execute("""
            SELECT txn_id, timestamp, username, recipient, amount, deepfake_prob, status
            FROM transactions_v2
            WHERE username=? AND (status LIKE '%Blocked%' OR status LIKE '%Flagged%' OR status LIKE '%Held%')
            ORDER BY timestamp DESC LIMIT 10
        """, (session["username"],))
    rows = c.fetchall()
    conn.close()
    alerts = [
        {
            "txn_id": r[0],
            "timestamp": r[1],
            "username": r[2],
            "recipient": r[3],
            "amount": int(r[4] or 0),
            "deepfake_prob": r[5],
            "status": r[6]
        }
        for r in rows
    ]
    return jsonify({"ok": True, "count": len(alerts), "alerts": alerts})


@admin_bp.route("/api/txn_report/<txn_id>")
def api_txn_report(txn_id):
    if "username" not in session:
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    report = generate_txn_ai_report(txn_id.strip(), session["username"], session["role"])
    return jsonify(report)


@admin_bp.route("/api/admin/toggle_freeze", methods=["POST"])
def admin_toggle_freeze():
    if "username" not in session or session.get("role") != "admin":
        return jsonify({"ok": False, "msg": "Admin privileges required."}), 403
    target = (request.get_json() or {}).get("username", "").strip()
    if not target or target == "admin":
        return jsonify({"ok": False, "msg": "Cannot suspend admin account."})

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT is_frozen FROM users_v2 WHERE username=?", (target,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"ok": False, "msg": "User not found."})

    new_state = 0 if row[0] else 1
    c.execute("UPDATE users_v2 SET is_frozen=? WHERE username=?", (new_state, target))
    conn.commit()
    conn.close()
    state_label = "SUSPENDED" if new_state else "REACTIVATED"
    return jsonify({
        "ok": True,
        "is_frozen": bool(new_state),
        "msg": f"Account '{target}' is now {state_label}."
    })


@admin_bp.route("/api/admin/review_txn", methods=["POST"])
def admin_review_txn():
    if "username" not in session or session.get("role") != "admin":
        return jsonify({"ok": False, "msg": "Admin privileges required."}), 403
    data = request.get_json() or {}
    txn_id = data.get("txn_id", "").strip()
    decision = data.get("decision", "").strip()

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT username, amount, status FROM transactions_v2 WHERE txn_id=?", (txn_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"ok": False, "msg": "Transaction not found."})

    uname, amt, cur_status = row[0], int(row[1] or 0), row[2]
    if "Approved" in cur_status:
        conn.close()
        return jsonify({"ok": False, "msg": "Transaction already approved."})

    if decision == "approve":
        c.execute("SELECT balance FROM users_v2 WHERE username=?", (uname,))
        bal = int(c.fetchone()[0] or 0)
        if amt > bal:
            conn.close()
            return jsonify({"ok": False, "msg": f"Insufficient balance in '{uname}' account (₹{bal:,})."})
        c.execute("UPDATE users_v2 SET balance=? WHERE username=?", (bal - amt, uname))
        c.execute("UPDATE transactions_v2 SET status=? WHERE txn_id=?", ("Approved (Admin Verified)", txn_id))
        msg = f"{txn_id} approved & ₹{amt:,} debited from {uname}."
    else:
        c.execute("UPDATE transactions_v2 SET status=? WHERE txn_id=?", ("Blocked (Admin Rejected)", txn_id))
        msg = f"{txn_id} permanently blocked."

    conn.commit()
    conn.close()
    return jsonify({"ok": True, "msg": msg})


@admin_bp.route("/api/batch_scan", methods=["POST"])
def api_batch_scan():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    cfg = get_settings()
    cutoff = cfg["cutoff"]

    records = []
    if "csv_file" in request.files and request.files["csv_file"].filename:
        df_csv = pd.read_csv(request.files["csv_file"].stream)
        for idx, row in df_csv.head(500).iterrows():
            amt = int(float(row.get("amount", row.get("Amount", random.randint(1000, 95000)))))
            rec = str(row.get("recipient", row.get("Recipient", f"merchant_{idx}@upi")))
            f_prob = float(row.get("deepfake_prob", row.get("fraud_prob", round(random.uniform(1.0, 98.0), 1))))
            verdict = "FRAUD BLOCKED" if f_prob >= cutoff or amt > 120000 else "SAFE"
            records.append({"txn_id": str(row.get("txn_id", f"BATCH-{1000+idx}")), "amount": amt, "recipient": rec, "time": str(row.get("timestamp", "12:15 PM")), "prob": round(f_prob, 1), "verdict": verdict})
    else:
        merchants = ["merchant.store@okaxis", "fast.crypto@ybl", "amazon.pay@icici", "unknown.pay@axl", "flipkart@axis", "crypto.vault@upi"]
        for i in range(50):
            is_bad = i in [2, 9, 17, 28, 39]
            amt = random.randint(45000, 95000) if is_bad else random.randint(500, 24000)
            f_prob = round(random.uniform(76.0, 97.4), 1) if is_bad else round(random.uniform(0.2, 8.5), 1)
            records.append({"txn_id": f"TXN-{984100 + i}", "amount": amt, "recipient": random.choice(merchants), "time": f"0{random.randint(1,9)}:{random.randint(10,59)} AM" if is_bad else f"{random.randint(10,12)}:{random.randint(10,59)} PM", "prob": f_prob, "verdict": "FRAUD BLOCKED" if f_prob >= cutoff else "SAFE"})

    flagged = [r for r in records if r["verdict"] == "FRAUD BLOCKED"]
    total = len(records)
    return jsonify({"ok": True, "total": total, "safe": total - len(flagged), "flagged_count": len(flagged), "flagged_rows": flagged})


@admin_bp.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if "username" not in session:
        return jsonify({"ok": False}), 401
    if request.method == "GET":
        s = get_settings()
        if session.get("role") != "admin":
            s["api_key"] = ""
        s["is_admin"] = session.get("role") == "admin"
        return jsonify(s)

    if session.get("role") != "admin":
        return jsonify({"ok": False, "msg": "Admin privileges required."}), 403

    data = request.get_json()
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE settings SET cutoff=?, auto_freeze=?, otp_enabled=?, gradcam_enabled=?, instant_alerts=?, llm_provider=?, api_key=? WHERE id=1", (
        int(data.get("cutoff", 50)), 1 if data.get("auto_freeze", True) else 0,
        1 if data.get("otp_enabled", True) else 0, 1 if data.get("gradcam_enabled", True) else 0,
        1 if data.get("instant_alerts", True) else 0, data.get("llm_provider", "Local Free Copilot"), data.get("api_key", "")
    ))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "msg": "Settings saved."})


@admin_bp.route("/api/export_csv")
def api_export_csv():
    if "username" not in session:
        return redirect(url_for("auth.login_page"))
    conn = get_db()
    if session["role"] == "admin":
        df = pd.read_sql_query("SELECT * FROM transactions_v2 ORDER BY timestamp DESC", conn)
    else:
        df = pd.read_sql_query("SELECT * FROM transactions_v2 WHERE username=? ORDER BY timestamp DESC", conn, params=(session["username"],))
    conn.close()
    return Response(df.to_csv(index=False), mimetype="text/csv", headers={"Content-Disposition": "attachment;filename=fraudshield_audit.csv"})


@admin_bp.route("/api/chat", methods=["POST"])
def api_chat():
    if "username" not in session:
        return jsonify({"reply": "Please login first.", "action": None}), 401
    data = request.get_json() or {}
    query = data.get("query", "").strip()
    result = process_assistant_query(query, session["username"], session["role"])
    return jsonify(result)


@admin_bp.route("/graphs/<path:filename>")
def serve_graph(filename):
    return send_from_directory(current_app.root_path, filename)