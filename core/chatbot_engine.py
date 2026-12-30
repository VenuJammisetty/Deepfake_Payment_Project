import os
import re
import json
import datetime
import urllib.request
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from core.database import get_db, get_settings
from core.fraud_rules import predict_prepayment_risk

TRAINING_DATA = [
    ("hi", "greeting"), ("hello", "greeting"), ("hai", "greeting"), ("hii", "greeting"),
    ("hey there", "greeting"), ("good morning", "greeting"), ("good evening", "greeting"),
    ("how are you", "greeting"), ("hello bot", "greeting"),

    ("thank you", "thanks"), ("thanks a lot", "thanks"), ("ok cool", "thanks"),
    ("nice job", "thanks"), ("bye", "thanks"), ("got it thanks", "thanks"),

    ("how can i transfer money", "how_transfer"), ("how to send money", "how_transfer"),
    ("how to make a payment", "how_transfer"), ("steps to pay money", "how_transfer"),
    ("how to pay via upi or card", "how_transfer"),

    ("how to add money", "how_deposit"), ("how can i deposit funds", "how_deposit"),
    ("my balance is zero how to top up", "how_deposit"), ("add funds", "how_deposit"),

    ("what is my balance", "balance_bank"), ("check my account balance", "balance_bank"),
    ("how much money do i have", "balance_bank"), ("which bank is linked", "balance_bank"),
    ("my bank account details", "balance_bank"), ("what is my ifsc code", "balance_bank"),

    ("show my profile details", "kyc_pin"), ("what is my kyc status", "kyc_pin"),
    ("my pan card details", "kyc_pin"), ("how does transaction pin work", "kyc_pin"),
    ("forgot my password how to reset", "kyc_pin"),

    ("why was my latest transaction flagged", "why_blocked"), ("why was my payment blocked", "why_blocked"),
    ("why did it block my transfer", "why_blocked"), ("reason for deepfake alert", "why_blocked"),
    ("why is my transaction held", "why_blocked"), ("explain why latest txn failed", "why_blocked"),
    ("show failed transactions", "why_blocked"), ("why did latest transaction fail", "why_blocked"),

    ("show my recent transactions", "recent_txns"), ("check my last transaction", "recent_txns"),
    ("transaction history", "recent_txns"), ("list my recent payments", "recent_txns"),
    ("all transactions", "recent_txns"), ("recent platform activity", "recent_txns"),

    ("show live database stats", "stats"), ("how many transactions total", "stats"),
    ("how much money was protected", "stats"), ("fraud statistics summary", "stats"),
    ("show analytics summary", "stats"), ("success vs failed count", "stats"),
    ("how many failed and how many success", "stats"), ("monitoring summary", "stats"),

    ("who registered today", "new_users"), ("new registrations", "new_users"),
    ("show new users", "new_users"), ("latest signups", "new_users"),
    ("new accounts created today", "new_users"),

    ("show suspended users", "suspended_users"), ("who is frozen", "suspended_users"),
    ("list suspended accounts", "suspended_users"), ("blocked user accounts", "suspended_users"),
    ("reactivate suspended user", "suspended_users"),

    ("draft customer sms alert", "sms_alert"), ("write a fraud warning sms", "sms_alert"),
    ("generate sms alert message", "sms_alert"),

    ("how does the gan model work", "ai_model"), ("what is grad cam heatmap", "ai_model"),
    ("how do you detect deepfakes", "ai_model"),

    ("what security checks happen during payment", "security_rules"),
    ("how does luhn card check work", "security_rules"),

    ("show all registered users", "users_info"), ("list all users in database", "users_info"),
    ("existing users", "users_info"), ("all user accounts", "users_info"),
    ("what can you do", "app_help"), ("help", "app_help"),
]

_texts = [t for t, _ in TRAINING_DATA]
_labels = [lbl for _, lbl in TRAINING_DATA]
_vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True)
_X_train = _vectorizer.fit_transform(_texts)
_clf = LogisticRegression(C=6.0, max_iter=500)
_clf.fit(_X_train, _labels)


def build_app_context(username, role):
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT username, email, phone, role, created_at, bank_name, account_no, ifsc_code,
               balance, bank_verified, full_name, dob, pan_masked, city, kyc_verified
        FROM users_v2 WHERE username=?
    """, (username,))
    u = c.fetchone()

    user_profile = {}
    if u:
        acc_str = str(u[6] or "")
        user_profile = {
            "username": u[0],
            "email": u[1],
            "phone": u[2],
            "role": u[3],
            "created_at": u[4],
            "bank_name": u[5] or "Not Linked",
            "account_masked": f"•••• {acc_str[-4:]}" if acc_str else "Not Linked",
            "ifsc_code": u[7] or "-",
            "balance": int(u[8] or 0),
            "bank_verified": bool(u[9]),
            "full_name": u[10] or u[0],
            "dob": u[11] or "-",
            "pan_masked": u[12] or "Not Set",
            "city": u[13] or "-",
            "kyc_verified": bool(u[14])
        }

    if role == "admin":
        df = pd.read_sql_query("SELECT * FROM transactions_v2 ORDER BY timestamp DESC", conn)
        users_df = pd.read_sql_query("""
            SELECT username, email, phone, role, created_at, bank_name, account_no,
                   balance, bank_verified, kyc_verified, full_name, pan_masked, is_frozen
            FROM users_v2 ORDER BY id DESC
        """, conn)
    else:
        df = pd.read_sql_query(
            "SELECT * FROM transactions_v2 WHERE username=? ORDER BY timestamp DESC",
            conn, params=(username,)
        )
        users_df = pd.DataFrame()
    conn.close()

    rows = df.to_dict(orient="records") if not df.empty else []
    transfers = [r for r in rows if "Deposited" not in str(r.get("status", ""))]
    deposits = [r for r in rows if "Deposited" in str(r.get("status", ""))]
    approved = [r for r in transfers if "Approved" in str(r.get("status", ""))]
    blocked = [r for r in transfers if any(k in str(r.get("status", "")) for k in ["Blocked", "Flagged", "Held"])]
    held = [r for r in transfers if "Held" in str(r.get("status", ""))]

    region_stats = {}
    mode_stats = {}
    for r in transfers:
        reg = r.get("region") or "India"
        region_stats[reg] = region_stats.get(reg, 0) + int(r.get("amount") or 0)
        m = r.get("pay_mode") or "Other"
        mode_stats[m] = mode_stats.get(m, 0) + 1

    today_prefix = datetime.datetime.now().strftime("%Y-%m-%d")
    all_users = []
    if role == "admin" and not users_df.empty:
        for _, ur in users_df.iterrows():
            uname = ur["username"]
            u_txns = [r for r in transfers if r.get("username") == uname]
            u_succ = [r for r in u_txns if "Approved" in str(r.get("status", ""))]
            u_fail = [r for r in u_txns if any(k in str(r.get("status", "")) for k in ["Blocked", "Flagged", "Held"])]
            acc_s = str(ur["account_no"] or "")
            created_str = str(ur["created_at"] or "")
            all_users.append({
                "username": uname,
                "full_name": ur["full_name"] or uname,
                "email": ur["email"],
                "phone": ur["phone"],
                "role": ur["role"],
                "created_at": created_str,
                "is_new_today": created_str.startswith(today_prefix),
                "is_frozen": bool(ur["is_frozen"]),
                "bank": f"{ur['bank_name']} •••• {acc_s[-4:]}" if ur["bank_verified"] and acc_s else "Not Linked",
                "balance": int(ur["balance"] or 0),
                "kyc_verified": bool(ur["kyc_verified"]),
                "bank_verified": bool(ur["bank_verified"]),
                "pan_masked": ur["pan_masked"] or "-",
                "transfers": len(u_txns),
                "success_count": len(u_succ),
                "failed_count": len(u_fail),
                "frauds_blocked": len(u_fail)
            })

    cfg = get_settings()
    return {
        "user": user_profile,
        "role": role,
        "settings": {
            "deepfake_cutoff_pct": cfg["cutoff"],
            "auto_freeze": cfg["auto_freeze"],
            "otp_enabled": cfg["otp_enabled"],
            "gradcam_enabled": cfg["gradcam_enabled"],
            "llm_provider": cfg["llm_provider"]
        },
        "stats": {
            "total_transfers": len(transfers),
            "approved_count": len(approved),
            "approved_amount": sum(int(r.get("amount") or 0) for r in approved),
            "blocked_count": len(blocked),
            "blocked_amount": sum(int(r.get("amount") or 0) for r in blocked),
            "held_count": len(held),
            "held_amount": sum(int(r.get("amount") or 0) for r in held),
            "deposit_count": len(deposits),
            "deposit_amount": sum(int(r.get("amount") or 0) for r in deposits),
            "total_users": len(all_users),
            "new_users_today": len([a for a in all_users if a["is_new_today"]]),
            "suspended_users": len([a for a in all_users if a["is_frozen"]]),
            "region_volume": region_stats,
            "payment_modes": mode_stats
        },
        "recent_rows": rows[:30],
        "all_users": all_users
    }


def _try_parse_payment_command(query, username):
    q = query.strip()
    ql = q.lower()
    has_pay_verb = any(w in ql for w in ["send", "pay", "transfer", "pampu"])
    if not has_pay_verb:
        return None

    upi_match = re.search(r"([a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,})", q)
    amt_match = re.search(r"(?:₹|rs\.?|inr)?\s*(\d[\d,]{1,8})(?:\s*(?:rupees|rs|inr))?", ql)
    if not upi_match and not amt_match:
        return None

    recipient = upi_match.group(1) if upi_match else ""
    amount = int(amt_match.group(1).replace(",", "")) if amt_match else 0

    region = "India"
    if re.search(r"\b(us|usa|u\.s\.|america)\b", ql):
        region = "U.S."
    elif "china" in ql:
        region = "China"
    elif re.search(r"\b(eu|e\.u\.|europe)\b", ql):
        region = "E.U."
    elif "japan" in ql:
        region = "Japan"
    elif "other" in ql:
        region = "Others"

    conn = get_db()
    risk_preview = predict_prepayment_risk(username, recipient, amount, region, conn)
    conn.close()

    reasons_txt = ", ".join(risk_preview["reasons"])
    amt_txt = f"₹{amount:,}" if amount >= 10 else "amount"
    rec_txt = recipient if recipient else "recipient"

    reply = (
        f"Opening Payments: {amt_txt} -> {rec_txt} ({region})\n"
        f"Pre-Payment AI Risk: {risk_preview['risk_pct']}% ({risk_preview['risk_level']})\n"
        f"Signals: {reasons_txt}\n"
        f"Enter your PIN and complete face scan to confirm."
    )
    return {
        "reply": reply,
        "action": {
            "type": "prefill_payment",
            "recipient": recipient,
            "amount": amount if amount >= 10 else "",
            "region": region
        }
    }


def _try_external_llm(query, ctx, provider, api_key):
    role_scope = (
        "Admin Monitoring Assistant: provide platform-wide user registrations, suspended accounts, success vs failed transaction stats, and fraud risk summaries."
        if ctx.get("role") == "admin"
        else "Customer Assistant: provide account balance, KYC, transactions, and payment help."
    )
    system_prompt = (
        f"You are a concise FraudShield AI Assistant ({role_scope}). "
        "Use the live JSON context accurately without fluff or raw secrets.\n\n"
        f"CONTEXT:\n{json.dumps(ctx, default=str)}"
    )

    if "OpenAI" in provider and api_key.startswith("sk-"):
        payload = json.dumps({
            "model": "gpt-4o-mini",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": query}
            ]
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            return res["choices"][0]["message"]["content"]

    if "Gemini" in provider or api_key.startswith("AIza"):
        payload = json.dumps({
            "contents": [{"parts": [{"text": f"{system_prompt}\n\nUSER: {query}"}]}]
        }).encode("utf-8")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            return res["candidates"][0]["content"]["parts"][0]["text"]

    return None


def _answer_admin_query(q, intent, ctx):
    st = ctx["stats"]
    rows = ctx["recent_rows"]
    transfers = [r for r in rows if "Deposited" not in str(r.get("status", ""))]
    users = ctx["all_users"]
    cfg = ctx["settings"]

    if intent == "greeting":
        return (
            f"Admin Monitoring Summary:\n"
            f"• Users: {st['total_users']} (New Today: {st['new_users_today']} | Suspended: {st['suspended_users']})\n"
            f"• Transfers: {st['total_transfers']} | Success: {st['approved_count']} | Failed/Held: {st['blocked_count']}"
        )

    if intent == "new_users":
        new_list = [a for a in users if a["is_new_today"]]
        if new_list:
            lines = [f"• {a['username']} ({a['email']}) | KYC: {'OK' if a['kyc_verified'] else 'Pending'} | {a['created_at']}" for a in new_list]
            return f"New Registrations Today ({len(new_list)}):\n" + "\n".join(lines)
        recent_u = users[:5]
        lines = [f"• {a['username']} | Joined: {a['created_at']} | {'SUSPENDED' if a['is_frozen'] else 'ACTIVE'}" for a in recent_u]
        return "0 new registrations today. Latest registered accounts:\n" + "\n".join(lines)

    if intent == "suspended_users":
        susp = [a for a in users if a["is_frozen"]]
        if not susp:
            return f"0 suspended accounts. All {len(users)} accounts are currently active."
        lines = [f"• {a['username']} ({a['email']}) | Failed Txns: {a['failed_count']} | Balance: ₹{a['balance']:,}" for a in susp]
        return f"Suspended Accounts ({len(susp)}):\n" + "\n".join(lines)

    if intent == "users_info":
        lines = [
            f"• {a['username']} [{'SUSPENDED' if a['is_frozen'] else 'ACTIVE'}] — Success: {a['success_count']} | Failed: {a['failed_count']} | Bal: ₹{a['balance']:,}"
            for a in users[:12]
        ]
        return f"Registered Users ({len(users)}):\n" + "\n".join(lines)

    if intent in ("stats", "balance_bank", "how_transfer", "how_deposit"):
        top_flagged = max(users, key=lambda x: x["failed_count"], default=None)
        top_note = f"\n• Highest Failed/Flagged User: {top_flagged['username']} ({top_flagged['failed_count']} txns)" if top_flagged and top_flagged["failed_count"] > 0 else ""
        return (
            f"Platform Monitoring Stats:\n"
            f"• Registered Users: {st['total_users']} (New Today: {st['new_users_today']} | Suspended: {st['suspended_users']})\n"
            f"• Total Transfers: {st['total_transfers']}\n"
            f"• Success (Approved): {st['approved_count']} (₹{st['approved_amount']:,})\n"
            f"• Failed / Blocked / Held: {st['blocked_count']} (₹{st['blocked_amount']:,} protected)"
            f"{top_note}"
        )

    if intent == "why_blocked":
        bad = [r for r in transfers if any(k in str(r.get("status", "")) for k in ["Blocked", "Flagged", "Held"])]
        if not bad:
            return f"No failed or blocked transactions across {st['total_transfers']} platform transfers."
        lines = [
            f"• {r['txn_id']} | User: {r['username']} | ₹{int(r['amount']):,} -> {r['recipient']} | {r['status']} ({r['deepfake_prob']}% fake)"
            for r in bad[:5]
        ]
        return f"Latest Failed / Blocked / Held Transactions ({len(bad)} total):\n" + "\n".join(lines)

    if intent == "recent_txns":
        if not transfers:
            return "No platform transfers yet."
        lines = [f"• {r['txn_id']} | {r['username']} | ₹{int(r['amount']):,} -> {r['recipient']} | {r['status']}" for r in transfers[:6]]
        return "Latest Platform Transfers:\n" + "\n".join(lines)

    if intent == "sms_alert":
        if not transfers:
            return "No transfers to generate alert."
        last = transfers[0]
        return f"Security Notice ({last['txn_id']}): User '{last['username']}' transfer of ₹{int(last['amount']):,} to {last['recipient']} marked [{last['status']}] (Risk {last['risk_score']}/100)."

    if intent == "security_rules" or intent == "ai_model":
        return f"Active Cutoff: {cfg['deepfake_cutoff_pct']}% | Auto-Freeze: {'ON' if cfg['auto_freeze'] else 'OFF'} | OTP ≥ ₹50k: {'ON' if cfg['otp_enabled'] else 'OFF'}."

    return (
        "Admin Assistant — Ask about:\n"
        "• 'Who registered today?' / 'List all users'\n"
        "• 'Show suspended users'\n"
        "• 'Success vs failed summary' / 'Show stats'\n"
        "• 'Why was latest transaction blocked?' / 'Check <username>'"
    )


def answer_with_trained_ml(query, ctx):
    q = query.lower().strip()
    u = ctx["user"]
    st = ctx["stats"]
    rows = ctx["recent_rows"]
    transfers = [r for r in rows if "Deposited" not in str(r.get("status", ""))]
    cfg = ctx["settings"]

    txn_match = re.search(r"(txn-\d+|dep-\d+)", q, re.IGNORECASE)
    if txn_match:
        target = txn_match.group(1).upper()
        found = next((r for r in rows if str(r.get("txn_id", "")).upper() == target), None)
        if found:
            return (
                f"Transaction {found['txn_id']}:\n"
                f"• User: {found['username']} | Time: {found['timestamp']}\n"
                f"• From: {found.get('sender_account', 'Bank')} -> {found['recipient']}\n"
                f"• Amount: ₹{int(found['amount']):,} ({found.get('region', 'India')})\n"
                f"• Deepfake: {found['deepfake_prob']}% | Risk: {found['risk_score']}/100\n"
                f"• Status: {found['status']}"
            )
        return f"Transaction {target} not found."

    if ctx["role"] == "admin" and ctx["all_users"]:
        for au in ctx["all_users"]:
            if re.search(rf"\b{re.escape(au['username'].lower())}\b", q):
                status_lbl = "SUSPENDED" if au["is_frozen"] else "ACTIVE"
                return (
                    f"User {au['username']} [{status_lbl}]:\n"
                    f"• Joined: {au['created_at']} | Email: {au['email']} | Phone: {au['phone']}\n"
                    f"• Bank: {au['bank']} | Balance: ₹{au['balance']:,} | KYC: {'Verified' if au['kyc_verified'] else 'Pending'}\n"
                    f"• Transfers: {au['transfers']} (Success: {au['success_count']} | Failed/Blocked: {au['failed_count']})"
                )

    vec = _vectorizer.transform([q])
    probs = _clf.predict_proba(vec)[0]
    best_idx = int(probs.argmax())
    intent = _clf.classes_[best_idx]
    if float(probs[best_idx]) < 0.16:
        intent = "app_help"

    if ctx["role"] == "admin":
        if intent == "thanks":
            return "Done."
        return _answer_admin_query(q, intent, ctx)

    if intent == "greeting":
        return f"Hello {u.get('full_name', u.get('username'))}. Balance: ₹{u.get('balance', 0):,} | Transfers: {st['total_transfers']} | Blocked: {st['blocked_count']}."

    if intent == "thanks":
        return "Done. Let me know if you need anything else."

    if intent == "how_transfer":
        return "Open Payments -> enter UPI/Card, Amount, Region -> complete Face check & 4-digit PIN -> Pay."

    if intent == "how_deposit":
        return f"Open Payments -> click '+ Add Money' -> enter ₹100 to ₹5,00,000. Current balance: ₹{u.get('balance', 0):,}."

    if intent == "balance_bank":
        return f"Balance: ₹{u.get('balance', 0):,}\nBank: {u.get('bank_name')} ({u.get('account_masked')})\nIFSC: {u.get('ifsc_code')}"

    if intent == "kyc_pin":
        return f"Account: {u.get('full_name')} (@{u.get('username')})\nKYC: {'Verified' if u.get('kyc_verified') else 'Pending'} ({u.get('pan_masked')})\nEmail: {u.get('email')} | Phone: {u.get('phone')}"

    if intent == "why_blocked":
        bad = [r for r in transfers if any(k in str(r.get("status", "")) for k in ["Blocked", "Flagged", "Held"])]
        if not bad:
            return f"No blocked transactions. All {st['total_transfers']} transfers are clear."
        lb = bad[0]
        return f"{lb['txn_id']} ({lb['status']}): ₹{int(lb['amount']):,} to {lb['recipient']} | Deepfake: {lb['deepfake_prob']}% (Cutoff {cfg['deepfake_cutoff_pct']}%) | Risk: {lb['risk_score']}/100."

    if intent == "recent_txns":
        if not rows:
            return "No transactions yet."
        return "\n".join([f"• {r['txn_id']} | ₹{int(r['amount']):,} -> {r['recipient']} | {r['status']}" for r in rows[:5]])

    if intent == "stats":
        return (
            f"Transfers: {st['total_transfers']} | Approved: {st['approved_count']} (₹{st['approved_amount']:,})\n"
            f"Blocked: {st['blocked_count']} (₹{st['blocked_amount']:,} protected) | Pending OTP: {st['held_count']}\n"
            f"Deposits: {st['deposit_count']} (₹{st['deposit_amount']:,})"
        )

    if intent == "sms_alert":
        if not transfers:
            return "No transactions to draft alert for."
        last = transfers[0]
        return f"Alert: Payment {last['txn_id']} of ₹{int(last['amount']):,} to {last['recipient']} marked [{last['status']}] (Risk {last['risk_score']}/100)."

    if intent == "ai_model":
        return "ConvNeXt-Tiny Discriminator + Grad-CAM Heatmap + NLP Scam UPI Classifier + Behavioral Risk Engine."

    if intent == "security_rules":
        return f"Checks: 4-digit PIN -> Luhn/UPI validation -> OpenCV Face & Liveness -> GAN Deepfake ({cfg['deepfake_cutoff_pct']}% cutoff) -> Behavioral + OTP."

    if intent == "users_info":
        return "Admin access required."

    return "Ask about balance, recent transactions, blocked payments, stats, or say 'Send 5000 to name@okaxis'."


def process_assistant_query(query, username, role):
    if not query or not query.strip():
        return {"reply": "Enter a message.", "action": None}

    if role != "admin":
        cmd = _try_parse_payment_command(query, username)
        if cmd:
            return cmd

    ctx = build_app_context(username, role)
    cfg = get_settings()
    api_key = (cfg.get("api_key") or "").strip()
    provider = cfg.get("llm_provider") or "Local Free Copilot"

    if not api_key:
        if os.environ.get("GEMINI_API_KEY"):
            api_key = os.environ["GEMINI_API_KEY"].strip()
            provider = "Google Gemini Pro"
        elif os.environ.get("OPENAI_API_KEY"):
            api_key = os.environ["OPENAI_API_KEY"].strip()
            provider = "OpenAI GPT-4o-mini"

    if api_key and provider != "Local Free Copilot":
        try:
            llm_ans = _try_external_llm(query, ctx, provider, api_key)
            if llm_ans:
                return {"reply": llm_ans, "action": None}
        except Exception:
            pass

    return {"reply": answer_with_trained_ml(query, ctx), "action": None}


def generate_chatbot_reply(query, username, role):
    return process_assistant_query(query, username, role)["reply"]


def generate_txn_ai_report(txn_id, username, role):
    conn = get_db()
    c = conn.cursor()
    if role == "admin":
        c.execute("""
            SELECT txn_id, timestamp, username, recipient, amount, pay_mode, region, device,
                   deepfake_prob, risk_score, status, card_info, sender_account, risk_breakdown
            FROM transactions_v2 WHERE txn_id=?
        """, (txn_id,))
    else:
        c.execute("""
            SELECT txn_id, timestamp, username, recipient, amount, pay_mode, region, device,
                   deepfake_prob, risk_score, status, card_info, sender_account, risk_breakdown
            FROM transactions_v2 WHERE txn_id=? AND username=?
        """, (txn_id, username))
    row = c.fetchone()
    conn.close()

    if not row:
        return {"ok": False, "msg": "Transaction not found."}

    try:
        rb = json.loads(row[13] or "{}")
    except Exception:
        rb = {}

    df_prob = float(row[8] or 0)
    risk_score = float(row[9] or 0)
    status = str(row[10] or "")
    amount = int(row[4] or 0)

    findings = []
    if "Deposited" in status:
        findings.append("Self bank account top-up verified via linked bank.")
    else:
        findings.append(f"GAN Biometric Score: {df_prob}% fake probability ({round(100 - df_prob, 2)}% authentic).")
        if rb.get("scam_prob", 0) >= 45:
            findings.append(f"NLP UPI Classifier flagged recipient pattern ({rb.get('scam_prob')}% scam risk).")
        for reason in rb.get("reasons", []):
            if reason not in findings:
                findings.append(reason)

    if "Blocked" in status or "Flagged" in status:
        verdict_label = "HIGH RISK — BLOCKED"
        recommendation = "Transaction halted automatically. Verify account holder identity before permitting transfers."
    elif "Held" in status:
        verdict_label = "ELEVATED RISK — OTP HOLD"
        recommendation = "Awaiting 6-digit dual-factor OTP confirmation."
    else:
        verdict_label = "VERIFIED — CLEARED"
        recommendation = "No suspicious anomaly detected."

    summary = (
        f"{row[0]} ({status}) for ₹{amount:,} from {row[12] or 'Bank'} to {row[3]} "
        f"in {row[6] or 'India'}. Overall AI Risk Score: {risk_score}/100."
    )

    return {
        "ok": True,
        "txn_id": row[0],
        "timestamp": row[1],
        "username": row[2],
        "recipient": row[3],
        "amount": amount,
        "pay_mode": row[5],
        "region": row[6],
        "device": row[7],
        "deepfake_prob": df_prob,
        "risk_score": risk_score,
        "status": status,
        "card_info": row[11],
        "sender_account": row[12] or "Bank",
        "verdict_label": verdict_label,
        "summary": summary,
        "findings": findings,
        "recommendation": recommendation,
        "breakdown": rb
    }