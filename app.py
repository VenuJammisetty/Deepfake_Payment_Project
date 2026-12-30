import os
import json
import sqlite3
import hashlib
import datetime
import urllib.request
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import streamlit as st
import torch
import torch.nn as nn
from torchvision import transforms
from torchvision.models import convnext_tiny
from PIL import Image

torch.set_num_threads(4)

st.set_page_config(
    page_title="SecurePay AI | Deepfake Fraud Shield",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    footer {visibility: hidden;}
    .hero-banner {
        background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 55%, #0284c7 100%);
        padding: 22px 28px;
        border-radius: 16px;
        color: white;
        margin-bottom: 22px;
        box-shadow: 0 8px 24px rgba(15, 23, 42, 0.18);
    }
    .hero-banner h1 {
        margin: 0;
        font-size: 28px;
        font-weight: 700;
        color: #ffffff;
    }
    .hero-banner p {
        margin: 6px 0 0 0;
        font-size: 15px;
        color: #cbd5e1;
    }
    .section-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 14px;
        padding: 18px 20px;
        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05);
        margin-bottom: 16px;
    }
    div[data-testid="stMetric"] {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-left: 5px solid #2563eb;
        border-radius: 12px;
        padding: 12px 16px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
    }
    div.stButton > button[kind="primary"] {
        background: linear-gradient(90deg, #1d4ed8 0%, #0284c7 100%);
        border: none;
        border-radius: 10px;
        padding: 10px 20px;
        font-weight: 600;
        box-shadow: 0 4px 12px rgba(29, 78, 216, 0.25);
    }
    .login-box {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 18px;
        padding: 28px;
        box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
    }
</style>
""", unsafe_allow_html=True)

DB_PATH = "payment_fraud.db"

def hash_pw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            password TEXT,
            role TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            txn_id TEXT PRIMARY KEY,
            timestamp TEXT,
            username TEXT,
            merchant TEXT,
            amount INTEGER,
            region TEXT,
            deepfake_prob REAL,
            risk_score REAL,
            status TEXT
        )
    """)
    c.execute("INSERT OR IGNORE INTO users (username, password, role) VALUES (?, ?, ?)", ("venu", hash_pw("1234"), "user"))
    c.execute("INSERT OR IGNORE INTO users (username, password, role) VALUES (?, ?, ?)", ("admin", hash_pw("admin123"), "admin"))
    conn.commit()
    conn.close()

def verify_user(username, password):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT username, role FROM users WHERE username=? AND password=?", (username, hash_pw(password)))
    row = c.fetchone()
    conn.close()
    return row

def register_user(username, password):
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", (username, hash_pw(password), "user"))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        return False

def save_txn(txn):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        INSERT INTO transactions (txn_id, timestamp, username, merchant, amount, region, deepfake_prob, risk_score, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        txn["Txn ID"], txn["Time"], txn["User"], txn["Merchant"],
        txn["Amount"], txn["Region"], txn["Deepfake Prob"], txn["Risk Score"], txn["Status"]
    ))
    conn.commit()
    conn.close()

def get_txns(username=None, role="admin"):
    conn = sqlite3.connect(DB_PATH)
    if role == "admin" or username is None:
        df = pd.read_sql_query("SELECT * FROM transactions ORDER BY timestamp DESC", conn)
    else:
        df = pd.read_sql_query("SELECT * FROM transactions WHERE username=? ORDER BY timestamp DESC", conn, params=(username,))
    conn.close()
    return df

init_db()

class Discriminator(nn.Module):
    def __init__(self):
        super().__init__()
        self.backbone = convnext_tiny(weights=None)
        self.backbone.classifier[2] = nn.Linear(768, 1)

    def forward(self, x):
        return self.backbone(x).squeeze(1)

@st.cache_resource
def load_model():
    model_paths = ["best_discriminator.pth", os.path.join("saved_models", "best_discriminator.pth")]
    model_path = next((p for p in model_paths if os.path.exists(p)), None)
    if model_path is None:
        return None
    model = Discriminator()
    model.load_state_dict(torch.load(model_path, map_location="cpu"))
    for p in model.parameters():
        p.requires_grad_(False)
    model.eval()
    return model

transform = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
])

def predict_with_heatmap(model, pil_img):
    resized_img = pil_img.resize((224, 224))
    tensor = transform(resized_img).unsqueeze(0).requires_grad_(True)
    feats = model.backbone.features(tensor)
    feats.retain_grad()
    pooled = model.backbone.avgpool(feats)
    logits = model.backbone.classifier(pooled).squeeze(1)
    prob_real = torch.sigmoid(logits).item()

    model.zero_grad()
    score = logits[0] if prob_real >= 0.5 else -logits[0]
    score.backward()
    grads = feats.grad[0]
    weights = grads.mean(dim=(1, 2), keepdim=True)
    cam = torch.relu((weights * feats[0]).sum(dim=0))
    if cam.max() == 0:
        cam = torch.abs((weights * feats[0]).sum(dim=0))
    cam = cam.detach().numpy()
    cam = (cam - cam.min()) / (cam.max() - cam.min() + 1e-8)

    cam_img = Image.fromarray(np.uint8(cam * 255)).resize((224, 224), Image.BILINEAR)
    cam_norm = np.array(cam_img) / 255.0
    heatmap_rgb = np.uint8(plt.get_cmap("jet")(cam_norm)[:, :, :3] * 255)
    orig_rgb = np.array(resized_img)
    blended = np.uint8(0.60 * orig_rgb + 0.40 * heatmap_rgb)
    heatmap_img = Image.fromarray(blended)

    return prob_real, resized_img, heatmap_img

def ask_local_chatbot(query, username, role, api_key=""):
    q = query.lower()
    df = get_txns(username, role)

    if api_key.strip().startswith("sk-"):
        try:
            context = f"User: {username}, Role: {role}, Recent Transactions: {df.head(3).to_dict(orient='records')}"
            payload = json.dumps({
                "model": "gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": f"You are an AI Payment Security Assistant for a GAN Deepfake Detection system. Context: {context}"},
                    {"role": "user", "content": query}
                ]
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key.strip()}"}
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"]
        except Exception as e:
            return f"External API error ({e}). Falling back to local assistant."

    if any(w in q for w in ["hi", "hello", "hey"]):
        return f"Hello **{username}**! I am your **SecurePay AI Assistant**. Click any quick button above or ask about your *last transaction*, *blocked payment*, or *GAN model*."

    if any(w in q for w in ["last", "recent", "status", "why", "blocked", "approved", "transaction", "payment"]):
        if df.empty:
            return "You haven't performed any transactions yet. Go to **Online Payment Verification** to test a payment!"
        last = df.iloc[0]
        if "Blocked" in last["status"]:
            return (
                f"🚨 **Blocked Transaction Report ({last['txn_id']})**\n\n"
                f"- **Amount:** ₹{last['amount']:,} to **{last['merchant']}**\n"
                f"- **Reason:** GAN Discriminator detected an **AI Deepfake face** with **{last['deepfake_prob']:.2f}%** confidence.\n"
                f"- **Risk Score:** **{last['risk_score']}/100 (HIGH)** — Transaction automatically blocked."
            )
        return (
            f"✅ **Approved Transaction Report ({last['txn_id']})**\n\n"
            f"- **Amount:** ₹{last['amount']:,} to **{last['merchant']}**\n"
            f"- **Reason:** Biometric face verified as **Genuine** (Deepfake probability: **{last['deepfake_prob']:.2f}%**, Risk Score: **{last['risk_score']}/100**)."
        )

    if any(w in q for w in ["stat", "how many", "total", "summary", "count", "saved"]):
        total = len(df)
        blocked = len(df[df["status"].str.contains("Blocked")]) if total > 0 else 0
        saved = int(df[df["status"].str.contains("Blocked")]["amount"].sum()) if blocked > 0 else 0
        return f"📊 **Security Summary:** Total Checks: **{total}** | Deepfake Frauds Blocked: **{blocked}** | Money Protected: **₹{saved:,}**."

    if any(w in q for w in ["gan", "model", "accuracy", "work", "deepfake", "pgd"]):
        return (
            "🧠 **How SecurePay AI Works:**\n"
            "- Trained a **GAN (Generator + ConvNeXt Discriminator)** with **PGD Adversarial Training** on 10,000 real & StyleGAN deepfake faces.\n"
            "- Achieved **99.70% Test Accuracy** and **0.9998 ROC-AUC**.\n"
            "- Generates a real-time **Grad-CAM Heatmap** highlighting facial manipulation zones."
        )

    return "Ask me about: **Last transaction status**, **Why payment was blocked**, **Fraud statistics**, or **How GAN works**."

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.username = None
    st.session_state.role = None
if "chat_history" not in st.session_state:
    st.session_state.chat_history = [
        {"role": "assistant", "content": "Hello! 👋 I am **SecurePay AI Assistant**. Ask me about your transactions, blocked frauds, or our GAN Deepfake detector!"}
    ]

if not st.session_state.logged_in:
    st.markdown("""
    <div class="hero-banner" style="text-align:center;">
        <h1>🛡️ SecurePay AI — Payment Deepfake & Fraud Shield</h1>
        <p>Biometric Online Payment Authentication Powered by Adversarial GAN & Explainable AI</p>
    </div>
    """, unsafe_allow_html=True)

    col_l, col_m, col_r = st.columns([1, 1.3, 1])
    with col_m:
        tab1, tab2 = st.tabs(["🔐 User / Admin Login", "📝 Register New Account"])
        with tab1:
            u = st.text_input("Username", key="login_u", placeholder="Enter username")
            p = st.text_input("Password", type="password", key="login_p", placeholder="Enter password")
            if st.button("Sign In to Portal", type="primary", use_container_width=True):
                res = verify_user(u, p)
                if res:
                    st.session_state.logged_in = True
                    st.session_state.username = res[0]
                    st.session_state.role = res[1]
                    st.rerun()
                else:
                    st.error("Invalid Username or Password")
            st.info("**Demo Logins:** Customer: `venu` / `1234`  |  Admin: `admin` / `admin123`")

        with tab2:
            nu = st.text_input("New Username", key="reg_u")
            npw = st.text_input("New Password", type="password", key="reg_p")
            if st.button("Create Account", use_container_width=True):
                if len(nu) >= 3 and len(npw) >= 4:
                    if register_user(nu, npw):
                        st.success("Account created! Switch to Login tab.")
                    else:
                        st.error("Username already exists.")
                else:
                    st.warning("Username (min 3 chars) and Password (min 4 chars) required.")
    st.stop()

model = load_model()

st.sidebar.markdown("### 🛡️ SecurePay AI")
st.sidebar.info(f"👤 **{st.session_state.username}** (`{st.session_state.role.upper()}`)")
page = st.sidebar.radio(
    "Menu",
    [
        "💳 Payment Verification",
        "💬 Live Security Chatbot",
        "📊 Fraud Analytics Dashboard",
        "ℹ️ System Architecture"
    ]
)
st.sidebar.markdown("---")
if model is not None:
    st.sidebar.success("✅ GAN AI Engine Ready (99.70%)")
else:
    st.sidebar.error("❌ 'best_discriminator.pth' missing!")

if st.sidebar.button("🚪 Logout", use_container_width=True):
    st.session_state.logged_in = False
    st.session_state.username = None
    st.session_state.role = None
    st.rerun()

if page == "💳 Payment Verification":
    st.markdown("""
    <div class="hero-banner">
        <h1>💳 Online Payment Biometric & Deepfake Verification</h1>
        <p>Real-Time GAN Discriminator + Multi-Factor Transaction Risk Engine</p>
    </div>
    """, unsafe_allow_html=True)

    if model is None:
        st.warning("Please place `best_discriminator.pth` in your project folder.")
        st.stop()

    col1, col2 = st.columns([1, 1], gap="large")
    with col1:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.subheader("1️⃣ Payment Checkout Details")
        merchant = st.text_input("Merchant / Receiver", value="Amazon Pay India")
        amount = st.number_input("Transaction Amount (₹)", min_value=10, max_value=500000, value=25000, step=500)
        region = st.selectbox("Transaction Region", ["India", "U.S.", "China", "E.U.", "Japan", "Others"])
        pay_mode = st.selectbox("Payment Mode", ["UPI Face Pay", "Credit Card + Biometric", "NetBanking KYC"])
        st.markdown('</div>', unsafe_allow_html=True)

    with col2:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.subheader("2️⃣ Biometric Face Scan")
        input_method = st.radio("Capture Method", ["📁 Upload Face Image", "📷 Live Webcam"], horizontal=True)
        uploaded_img = None
        if input_method == "📁 Upload Face Image":
            file = st.file_uploader("Select Selfie / Face Image", type=["jpg", "jpeg", "png"])
            if file is not None:
                uploaded_img = Image.open(file).convert("RGB")
        else:
            cam_file = st.camera_input("Take Photo via Webcam")
            if cam_file is not None:
                uploaded_img = Image.open(cam_file).convert("RGB")
        st.markdown('</div>', unsafe_allow_html=True)

    if uploaded_img is not None:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        c1, c2 = st.columns([1, 2.5])
        with c1:
            st.image(uploaded_img, caption="Uploaded Face", width=210)
        with c2:
            st.subheader("Ready for AI Security Verification")
            st.write(f"**Account:** `{st.session_state.username}` | **Merchant:** `{merchant}` | **Amount:** `₹{amount:,}` | **Mode:** `{pay_mode}`")
            verify_btn = st.button("🔍 Verify Identity & Process Payment", type="primary")
        st.markdown('</div>', unsafe_allow_html=True)

        if verify_btn:
            with st.spinner("Scanning facial features with GAN Discriminator..."):
                prob_real, cropped_img, heatmap_img = predict_with_heatmap(model, uploaded_img)
                prob_fake = 1.0 - prob_real
                ai_fraud_pct = prob_fake * 100
                meta_risk = (15 if amount > 50000 else 0) + (15 if amount > 150000 else 0) + (10 if region == "Others" else 0)
                risk_score = min(100.0, round(0.85 * ai_fraud_pct + meta_risk, 2))
                txn_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                txn_id = f"TXN{datetime.datetime.now().strftime('%H%M%S')}"

            if prob_real >= 0.5:
                st.success(f"### ✅ GENUINE USER VERIFIED — PAYMENT APPROVED! ({txn_id})")
                status = "Approved (Real)"
            else:
                st.error(f"### 🚨 AI DEEPFAKE DETECTED — FRAUD ALERT! PAYMENT BLOCKED! ({txn_id})")
                status = "Blocked (Deepfake)"

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("AI Prediction", "REAL FACE" if prob_real >= 0.5 else "AI DEEPFAKE")
            m2.metric("Authenticity", f"{prob_real*100:.2f}%")
            m3.metric("Deepfake Prob", f"{ai_fraud_pct:.2f}%")
            m4.metric("Risk Score", f"{risk_score}/100")

            st.subheader("🔥 Explainable AI: Facial Manipulation Heatmap (Grad-CAM)")
            h1, h2 = st.columns(2)
            h1.image(cropped_img, caption="Processed Input (224x224)", width=250)
            h2.image(heatmap_img, caption="GAN Attention / Manipulation Zones", width=250)

            save_txn({
                "Txn ID": txn_id,
                "Time": txn_time,
                "User": st.session_state.username,
                "Merchant": merchant,
                "Amount": amount,
                "Region": region,
                "Deepfake Prob": round(ai_fraud_pct, 2),
                "Risk Score": risk_score,
                "Status": status
            })

            receipt_text = (
                f"SECUREPAY AI TRANSACTION REPORT\n"
                f"Transaction ID: {txn_id}\nTime: {txn_time}\nUser: {st.session_state.username}\n"
                f"Merchant: {merchant}\nAmount: INR {amount}\nRegion: {region}\n"
                f"Deepfake Probability: {ai_fraud_pct:.2f}%\nRisk Score: {risk_score}/100\nStatus: {status}\n"
            )
            st.download_button("📄 Download Security Receipt", receipt_text, file_name=f"{txn_id}_report.txt")

elif page == "💬 Live Security Chatbot":
    st.markdown("""
    <div class="hero-banner">
        <h1>💬 Live AI Payment Security Assistant</h1>
        <p>Instant answers on transaction status, deepfake alerts, and GAN fraud detection</p>
    </div>
    """, unsafe_allow_html=True)

    with st.expander("⚙️ Optional: Connect OpenAI API Key (Leave blank for Free Local AI Assistant)"):
        ext_api_key = st.text_input("OpenAI API Key (Optional)", type="password", placeholder="sk-...")

    q_cols = st.columns(4)
    quick_q = None
    if q_cols[0].button("🔍 Last Txn Status", use_container_width=True):
        quick_q = "Check my last transaction status"
    if q_cols[1].button("🚨 Why Blocked?", use_container_width=True):
        quick_q = "Why was my payment blocked?"
    if q_cols[2].button("📊 Fraud Stats", use_container_width=True):
        quick_q = "Show fraud statistics"
    if q_cols[3].button("🧠 How GAN Works", use_container_width=True):
        quick_q = "How does the GAN model work?"

    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    typed_q = st.chat_input("Ask a question...")
    prompt = quick_q or typed_q

    if prompt:
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        reply = ask_local_chatbot(prompt, st.session_state.username, st.session_state.role, ext_api_key)
        st.session_state.chat_history.append({"role": "assistant", "content": reply})
        st.rerun()

elif page == "📊 Fraud Analytics Dashboard":
    st.markdown("""
    <div class="hero-banner">
        <h1>📊 Fraud Analytics & Model Evaluation Dashboard</h1>
        <p>Real-Time SQLite Transaction Logs & GAN Performance Metrics</p>
    </div>
    """, unsafe_allow_html=True)

    df = get_txns(st.session_state.username, st.session_state.role)
    total_txns = len(df)
    blocked_df = df[df["status"].str.contains("Blocked")] if total_txns > 0 else df
    approved_df = df[df["status"].str.contains("Approved")] if total_txns > 0 else df
    saved_amt = int(blocked_df["amount"].sum()) if len(blocked_df) > 0 else 0

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total Verifications", total_txns)
    k2.metric("Approved Payments", len(approved_df))
    k3.metric("Deepfake Frauds Blocked", len(blocked_df))
    k4.metric("Amount Protected", f"₹{saved_amt:,}")

    st.subheader("🗄️ Transaction Logs (SQLite Database)")
    if not df.empty:
        st.dataframe(df, use_container_width=True)
        csv_data = df.to_csv(index=False).encode("utf-8")
        st.download_button("📥 Export Fraud Report (CSV)", csv_data, file_name="fraud_logs.csv", mime="text/csv")

        c1, c2 = st.columns(2)
        with c1:
            st.write("**Transactions by Status**")
            st.bar_chart(df["status"].value_counts())
        with c2:
            st.write("**Transaction Volume by Region**")
            st.bar_chart(df.groupby("region")["amount"].sum())
    else:
        st.info("No transactions recorded yet. Test a payment in 'Payment Verification'.")

    st.markdown("---")
    st.subheader("📈 Trained GAN Model Performance (10,000 Train / 2,000 Test)")
    g1, g2, g3 = st.columns(3)
    if os.path.exists("training_results.png"):
        g1.image("training_results.png", caption="GAN Training Loss & Accuracy")
    if os.path.exists("confusion_matrix.png"):
        g2.image("confusion_matrix.png", caption="Confusion Matrix (99.70% Acc)")
    if os.path.exists("roc_curve.png"):
        g3.image("roc_curve.png", caption="ROC-AUC Curve (0.9998)")

else:
    st.markdown("""
    <div class="hero-banner">
        <h1>ℹ️ System Architecture & Technical Specifications</h1>
        <p>Detection of AI Deepfake and Fraud in Online Payments Using GAN-Based Models</p>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="section-card">
        <h3>Core Architecture</h3>
        <ul>
            <li><b>Deep Learning Framework:</b> PyTorch (ConvNeXt-Tiny Discriminator + DCGAN Generator)</li>
            <li><b>Adversarial Robustness:</b> Projected Gradient Descent (PGD) Adversarial Training</li>
            <li><b>Dataset:</b> 10,000 Training + 2,000 Test Images (Real vs StyleGAN Deepfake Faces, 224x224)</li>
            <li><b>Explainable AI:</b> Grad-CAM Facial Manipulation Heatmap</li>
            <li><b>Database & Assistant:</b> SQLite3 Persistent Storage + Live Security Chatbot</li>
            <li><b>Achieved Metrics:</b> <b>99.70% Accuracy</b> | <b>99.50% Precision</b> | <b>99.90% Recall</b> | <b>0.9998 ROC-AUC</b></li>
        </ul>
    </div>
    """, unsafe_allow_html=True)