const IS_ADMIN_ROLE = (document.body?.dataset?.role || "") === "admin";
let selectedBlob = null;
let livenessBlob2 = null;
let currentLivenessChallenge = "blink";
let lastVerifyData = null;
let lastAiReport = null;
let camStream = null;
let otpCountdown = null;
let riskTimer = null;
let currentBalance = 0;
let allAuditRows = [];
let filteredAuditRows = [];
let allUsersList = [];
let currentUserFilter = "ALL";
let auditPage = 1;
const auditPageSize = 8;
let isCurrentAdmin = IS_ADMIN_ROLE;
const chartMap = {};

function updateLiveClock() {
    const el = document.getElementById("liveClock");
    if (!el) return;
    el.innerText = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
setInterval(updateLiveClock, 1000);
updateLiveClock();

/* ================= SIDEBAR & NAVIGATION ================= */
function toggleSidebar() {
    document.body.classList.toggle("sidebar-mini");
    localStorage.setItem("fs_sidebar_mini", document.body.classList.contains("sidebar-mini") ? "1" : "0");
}

if (localStorage.getItem("fs_sidebar_mini") === "1") {
    document.body.classList.add("sidebar-mini");
}

function clearActiveNavs() {
    document.querySelectorAll(".nav-item").forEach(b => b.classList.remove("active"));
}

function showTab(tabId, breadcrumb, heading, subtitle, btn) {
    ["home", "users", "portal", "xai", "insights", "copilot", "batch", "config"].forEach(t => {
        const el = document.getElementById("tab-" + t);
        if (el) el.classList.add("hidden");
    });
    const target = document.getElementById("tab-" + tabId);
    if (target) target.classList.remove("hidden");

    const bc = document.getElementById("breadcrumbText");
    const hd = document.getElementById("pageHeading");
    const sub = document.getElementById("pageSubtitle");
    if (bc && breadcrumb) bc.innerText = breadcrumb;
    if (hd && heading) hd.innerText = heading;
    if (sub) {
        if (subtitle) {
            sub.innerText = subtitle;
            sub.classList.remove("hidden");
        } else {
            sub.innerText = "";
            sub.classList.add("hidden");
        }
    }

    if (btn) {
        clearActiveNavs();
        btn.classList.add("active");
    }

    if (tabId === "home") {
        if (IS_ADMIN_ROLE) loadDashboard();
        else loadAccountInfo();
    }
    if (tabId === "portal") loadAccountInfo();
    if (tabId === "users" || tabId === "batch") loadDashboard();
    if (tabId === "insights") loadUserInsights();
    if (tabId === "copilot") loadIncidentContext();
    if (tabId === "config") loadSettings();
}

function openFilteredAudit(statusVal, btn) {
    showTab("batch", IS_ADMIN_ROLE ? "Admin / Transactions" : "Audit / Transactions", "Transactions", "", btn);
    const sel = document.getElementById("auditStatusFilter");
    if (sel) sel.value = statusVal;
    document.querySelectorAll("#tab-batch .filter-pill").forEach(p => {
        p.classList.toggle("active", p.dataset.filter === statusVal);
    });
    auditPage = 1;
    loadDashboard();
}

/* ================= CHARTS ================= */
function renderChart(canvasId, config) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    if (chartMap[canvasId]) {
        chartMap[canvasId].destroy();
    }
    chartMap[canvasId] = new Chart(canvas.getContext("2d"), config);
}

/* ================= MY INSIGHTS (USER) ================= */
async function loadUserInsights() {
    try {
        const res = await fetch("/api/user/insights");
        const d = await res.json();
        if (!d.ok) return;

        document.getElementById("insTotalSpent").innerText = "₹" + Number(d.total_spent || 0).toLocaleString();
        document.getElementById("insAvgTransfer").innerText = "₹" + Number(d.avg_transfer || 0).toLocaleString();
        document.getElementById("insMaxTransfer").innerText = "₹" + Number(d.max_transfer || 0).toLocaleString();
        document.getElementById("insProtected").innerText = "₹" + Number(d.protected_amt || 0).toLocaleString();

        const listEl = document.getElementById("insightsAlertsList");
        if (listEl) {
            listEl.innerHTML = (d.insights || []).map(item => {
                const cls = item.type === "danger"
                    ? "alert-box-danger"
                    : (item.type === "warn" ? "sms-toast" : "alert-box-success");
                const extraStyle = item.type === "warn"
                    ? "background:#FFFBEB; border-color:#FDE68A; color:#B45309; margin:0;"
                    : "margin:0;";
                return `<div class="${cls}" style="${extraStyle}"><b>${item.title}:</b> ${item.detail}</div>`;
            }).join("");
        }

        const mLabels = Object.keys(d.mode_vol || {});
        const mVals = Object.values(d.mode_vol || {});
        renderChart("insightsModeChart", {
            type: "doughnut",
            data: {
                labels: mLabels.length ? mLabels : ["No Data"],
                datasets: [{
                    data: mLabels.length ? mVals : [1],
                    backgroundColor: mLabels.length ? ["#04294A", "#16A34A", "#EA580C", "#2563EB"] : ["#E2E8F0"],
                    borderWidth: 2,
                    borderColor: "#FFFFFF"
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "58%",
                plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } }
            }
        });

        const tr = d.trend || [];
        renderChart("insightsTrendChart", {
            type: "bar",
            data: {
                labels: tr.length ? tr.map(t => t.label) : ["No Data"],
                datasets: [
                    { label: "Approved (₹)", data: tr.length ? tr.map(t => t.approved) : [0], backgroundColor: "#16A34A", borderRadius: 6 },
                    { label: "Blocked / Held (₹)", data: tr.length ? tr.map(t => t.blocked) : [0], backgroundColor: "#DC2626", borderRadius: 6 }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
                scales: { y: { beginAtZero: true } }
            }
        });

        const rLabels = Object.keys(d.region_vol || {});
        const rVals = Object.values(d.region_vol || {});
        renderChart("insightsRegionChart", {
            type: "bar",
            data: {
                labels: rLabels.length ? rLabels : ["India"],
                datasets: [{
                    label: "Volume (₹)",
                    data: rLabels.length ? rVals : [0],
                    backgroundColor: ["#04294A", "#2563EB", "#16A34A", "#F59E0B", "#8B5CF6", "#DC2626"],
                    borderRadius: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { position: "bottom" } },
                scales: { y: { beginAtZero: true } }
            }
        });
    } catch (e) {}
}

/* ================= LIVE VALIDATION & AI PRE-PAYMENT RISK ================= */
function luhnValidJS(num) {
    const digits = num.replace(/\D/g, "");
    if (digits.length !== 16) return false;
    let sum = 0;
    for (let i = 0; i < 16; i++) {
        let d = parseInt(digits[15 - i], 10);
        if (i % 2 === 1) {
            d *= 2;
            if (d > 9) d -= 9;
        }
        sum += d;
    }
    return sum % 10 === 0;
}

function liveValidateUpi() {
    const inp = document.getElementById("recipient");
    const hint = document.getElementById("hintRecipient");
    if (!inp || !hint) return;
    const v = inp.value.trim();
    inp.classList.remove("is-valid", "is-invalid");
    hint.classList.remove("hint-ok", "hint-err");

    if (!v) {
        hint.innerText = "";
        return;
    }
    if (/^[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}$/.test(v)) {
        inp.classList.add("is-valid");
        hint.classList.add("hint-ok");
        hint.innerText = "✓ Valid UPI ID";
    } else {
        inp.classList.add("is-invalid");
        hint.classList.add("hint-err");
        hint.innerText = "Invalid UPI ID";
    }
}

function liveUpdateAmountAndRisk() {
    const amtEl = document.getElementById("amount");
    const hintEl = document.getElementById("hintAmount");
    if (!amtEl || !hintEl) return;

    const raw = amtEl.value.trim();
    amtEl.classList.remove("is-valid", "is-invalid");
    hintEl.classList.remove("hint-ok", "hint-err", "hint-info");

    if (!raw) {
        hintEl.innerText = "";
        return;
    }

    const amt = Number(raw);
    if (amt < 10) {
        amtEl.classList.add("is-invalid");
        hintEl.classList.add("hint-err");
        hintEl.innerText = "Minimum ₹10";
    } else if (amt > currentBalance) {
        amtEl.classList.add("is-invalid");
        hintEl.classList.add("hint-err");
        hintEl.innerText = `Exceeds balance (₹${currentBalance.toLocaleString()})`;
    } else {
        amtEl.classList.add("is-valid");
        hintEl.classList.add("hint-ok");
        hintEl.innerText = `Balance after transfer: ₹${(currentBalance - amt).toLocaleString()}`;
    }
}

function schedulePrePaymentRisk() {
    if (riskTimer) clearTimeout(riskTimer);
    riskTimer = setTimeout(runPrePaymentRisk, 260);
}

async function runPrePaymentRisk() {
    const box = document.getElementById("liveRiskBox");
    if (!box) return;

    const mode = document.getElementById("payMode")?.value || "";
    const isCard = mode.includes("Card");
    const recipient = (isCard ? document.getElementById("cardHolder")?.value : document.getElementById("recipient")?.value || "").trim();
    const amountRaw = (document.getElementById("amount")?.value || "").trim();
    const region = document.getElementById("region")?.value || "";

    if (!recipient && !amountRaw) {
        box.classList.add("hidden");
        return;
    }

    try {
        const res = await fetch("/api/predict_risk", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ recipient, amount: Number(amountRaw || 0), region: region || "India" })
        });
        const d = await res.json();
        if (!d.ok) return;

        box.classList.remove("hidden", "risk-low", "risk-med", "risk-high");
        const lbl = document.getElementById("aiPredictLabel");
        const badge = document.getElementById("aiPredictBadge");
        const fill = document.getElementById("aiPredictFill");
        const reasons = document.getElementById("aiPredictReasons");

        const scamNote = d.scam_prob >= 45 ? ` • Scam NLP: ${d.scam_prob}%` : "";
        lbl.innerText = `AI Risk Prediction: ${d.risk_pct}%${scamNote}`;
        badge.innerText = d.risk_level;
        fill.style.width = Math.max(6, d.risk_pct) + "%";
        reasons.innerText = (d.reasons || []).join(" • ");

        if (d.risk_level === "HIGH") {
            box.classList.add("risk-high");
            badge.className = "badge-danger";
            fill.style.background = "#DC2626";
        } else if (d.risk_level === "MEDIUM") {
            box.classList.add("risk-med");
            badge.className = "badge-warn";
            fill.style.background = "#F59E0B";
        } else {
            box.classList.add("risk-low");
            badge.className = "badge-success";
            fill.style.background = "#16A34A";
        }
    } catch (e) {}
}

/* ================= QR & CONTACTS ================= */
function renderMyQrCode(username, fullName) {
    const box = document.getElementById("myQrBox");
    if (!box || typeof QRCode === "undefined") return;
    box.innerHTML = "";
    const upiUri = `upi://pay?pa=${username}@fraudshield&pn=${encodeURIComponent(fullName || username)}&cu=INR`;
    new QRCode(box, { text: upiUri, width: 112, height: 112, colorDark: "#0F172A", colorLight: "#FFFFFF" });
    const lbl = document.getElementById("myQrUpiLabel");
    if (lbl) lbl.innerText = `${username}@fraudshield`;
}

function selectBeneficiary(upi) {
    document.getElementById("payMode").value = "IMPS / UPI Instant Transfer";
    togglePayFields();
    const rec = document.getElementById("recipient");
    rec.value = upi;
    liveValidateUpi();
    schedulePrePaymentRisk();
}

function renderBeneficiaries(list) {
    const chips = document.getElementById("portalBenChips");
    if (chips) {
        chips.innerHTML = "";
        list.forEach(b => {
            chips.innerHTML += `<button type="button" class="ben-chip" onclick="selectBeneficiary('${b.upi_id}')">${b.label}</button>`;
        });
    }
    const manage = document.getElementById("benManageList");
    if (manage) {
        manage.innerHTML = "";
        if (!list.length) {
            manage.innerHTML = `<div style="font-size:12px; color:#64748B; padding:6px 0;">No saved contacts.</div>`;
        } else {
            list.forEach(b => {
                manage.innerHTML += `<div style="display:flex; justify-content:space-between; align-items:center; padding:7px 6px; border-bottom:1px solid #F1F5F9; font-size:12.5px;"><span><b>${b.label}</b> — ${b.upi_id}</span><button type="button" class="btn-danger-sm" onclick="deleteBeneficiary(${b.id})">Remove</button></div>`;
            });
        }
    }
}

async function addBeneficiary() {
    const label = document.getElementById("newBenLabel").value.trim();
    const upi_id = document.getElementById("newBenUpi").value.trim();
    const msg = document.getElementById("benMsg");
    const res = await fetch("/api/beneficiaries", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label, upi_id })
    });
    const d = await res.json();
    msg.className = "live-hint " + (d.ok ? "hint-ok" : "hint-err");
    msg.innerText = d.msg;
    if (d.ok) {
        document.getElementById("newBenLabel").value = "";
        document.getElementById("newBenUpi").value = "";
        await loadAccountInfo();
    }
}

async function deleteBeneficiary(id) {
    await fetch(`/api/beneficiaries/${id}`, { method: "DELETE" });
    await loadAccountInfo();
}

async function scanQrImage(event) {
    const file = event.target.files[0];
    if (!file) return;
    const msg = document.getElementById("qrScanMsg");
    msg.className = "live-hint hint-info";
    msg.innerText = "Scanning...";
    const fd = new FormData();
    fd.append("image", file);
    const res = await fetch("/api/qr/scan", { method: "POST", body: fd });
    const d = await res.json();
    if (d.ok) {
        if (!document.getElementById("payMode").value) {
            document.getElementById("payMode").value = "IMPS / UPI Instant Transfer";
            togglePayFields();
        }
        document.getElementById("recipient").value = d.upi_id;
        liveValidateUpi();
        if (d.amount && Number(d.amount) >= 10) {
            document.getElementById("amount").value = d.amount;
            liveUpdateAmountAndRisk();
        }
        schedulePrePaymentRisk();
        msg.className = "live-hint hint-ok";
        msg.innerText = `✓ ${d.upi_id}`;
    } else {
        msg.className = "live-hint hint-err";
        msg.innerText = d.msg;
    }
    event.target.value = "";
}

/* ================= USER SECURITY CONTROLS ================= */
async function updateDailyLimit() {
    const limitVal = document.getElementById("cfgDailyLimit").value;
    const msg = document.getElementById("dailyLimitMsg");
    const res = await fetch("/api/user/daily_limit", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ daily_limit: limitVal })
    });
    const d = await res.json();
    msg.className = "live-hint " + (d.ok ? "hint-ok" : "hint-err");
    msg.innerText = d.msg;
    if (d.ok) {
        document.getElementById("cfgDailyLimit").value = "";
        await loadAccountInfo();
    }
}

async function changeUserPin() {
    const current_pin = document.getElementById("curPinInput").value.trim();
    const new_pin = document.getElementById("newPinInput").value.trim();
    const confirm_pin = document.getElementById("confPinInput").value.trim();
    const msg = document.getElementById("changePinMsg");
    const res = await fetch("/api/user/change_pin", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_pin, new_pin, confirm_pin })
    });
    const d = await res.json();
    msg.className = "live-hint " + (d.ok ? "hint-ok" : "hint-err");
    msg.innerText = d.msg;
    if (d.ok) {
        document.getElementById("curPinInput").value = "";
        document.getElementById("newPinInput").value = "";
        document.getElementById("confPinInput").value = "";
    }
}

async function triggerPanicFreeze() {
    if (!confirm("Freeze account immediately?")) return;
    const res = await fetch("/api/user/panic_freeze", { method: "POST" });
    const d = await res.json();
    if (d.ok) window.location.href = d.redirect || "/login";
    else alert(d.msg || "Failed.");
}

/* ================= ALERTS ================= */
function toggleNotifDropdown() {
    const dd = document.getElementById("notifDropdown");
    if (!dd) return;
    dd.classList.toggle("hidden");
    if (!dd.classList.contains("hidden")) loadAlerts();
}

async function loadAlerts() {
    try {
        const res = await fetch("/api/alerts");
        const d = await res.json();
        if (!d.ok) return;
        const badge = document.getElementById("notifBadge");
        if (badge) {
            badge.innerText = d.count;
            badge.classList.toggle("hidden", d.count === 0);
        }
        const list = document.getElementById("notifList");
        if (list) {
            if (!d.alerts.length) {
                list.innerHTML = `<div style="font-size:12px; color:#64748B; padding:12px 0; text-align:center;">No alerts.</div>`;
            } else {
                list.innerHTML = d.alerts.map(a =>
                    `<div class="notif-item" style="cursor:pointer;" onclick="openAiTxnReport('${a.txn_id}')"><b>${a.txn_id}</b> — ${a.status}<br>${a.username} • ₹${a.amount.toLocaleString()} → ${a.recipient}<br><span style="color:#991B1B;">${a.deepfake_prob}% • ${a.timestamp}</span></div>`
                ).join("");
            }
        }
    } catch (e) {}
}

function getStatusBadgeHtml(status) {
    if (status.includes("Blocked") || status.includes("Flagged")) {
        return `<span class="badge-danger"><span class="status-dot"></span>${status}</span>`;
    }
    if (status.includes("Held")) {
        return `<span class="badge-warn"><span class="status-dot"></span>${status}</span>`;
    }
    return `<span class="badge-success"><span class="status-dot"></span>${status}</span>`;
}

/* ================= USER ACCOUNT & HOME DATA ================= */
async function loadAccountInfo() {
    if (IS_ADMIN_ROLE) return;
    const res = await fetch("/api/account_info");
    if (res.status === 403) {
        window.location.href = "/login";
        return;
    }
    const d = await res.json();
    if (!d.ok) return;

    currentBalance = Number(d.balance || 0);
    renderMyQrCode(d.username, d.full_name);
    renderBeneficiaries(d.beneficiaries || []);

    const limit = Number(d.daily_limit || 200000);
    const spent = Number(d.today_spent || 0);
    const pct = Math.min(100, Math.round((spent / Math.max(1, limit)) * 100));
    const lbl = document.getElementById("dailySpentLabel");
    const bar = document.getElementById("dailyLimitBar");
    const limInp = document.getElementById("cfgDailyLimit");
    if (lbl) lbl.innerText = `Used Today: ₹${spent.toLocaleString()} / ₹${limit.toLocaleString()} (${pct}%)`;
    if (bar) bar.style.width = pct + "%";
    if (limInp) limInp.placeholder = `Current: ₹${limit.toLocaleString()}`;

    const bankSec = document.getElementById("bankLinkSection");
    const trnSec = document.getElementById("transferSection");
    if (bankSec && trnSec) {
        if (!d.bank_verified) {
            bankSec.classList.remove("hidden");
            trnSec.classList.add("hidden");
            return;
        }
        bankSec.classList.add("hidden");
        trnSec.classList.remove("hidden");
        const masked = "•••• " + String(d.account_no).slice(-4);
        document.getElementById("verifiedBankLabel").innerText = `${d.bank_name} (${masked})`;
        document.getElementById("verifiedIfscLabel").innerText = `IFSC: ${d.ifsc_code}`;
        document.getElementById("liveBalanceText").innerText = "₹" + currentBalance.toLocaleString();
        document.getElementById("zeroBalNotice").classList.toggle("hidden", currentBalance > 0);
    }

    const rBody = document.getElementById("portalRecentBody");
    if (rBody) {
        rBody.innerHTML = "";
        const txns = d.recent_txns || [];
        if (txns.length === 0) {
            rBody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:#64748B; padding:22px;">No transactions yet.</td></tr>`;
        } else {
            txns.forEach(r => {
                const initials = (r.recipient || "TX").slice(0, 2).toUpperCase();
                rBody.innerHTML += `
                    <tr>
                        <td style="font-weight:600; color:#04294A; cursor:pointer;" onclick="openAiTxnReport('${r.txn_id}')" title="Open AI Report">#${r.txn_id}</td>
                        <td>
                            <div class="cell-with-avatar">
                                <div class="row-avatar">${initials}</div>
                                <div>
                                    <div class="row-title">${r.recipient}</div>
                                    <div class="row-sub">${r.card_info || "Transfer"}</div>
                                </div>
                            </div>
                        </td>
                        <td>${getStatusBadgeHtml(r.status)}</td>
                        <td><span class="badge-neutral">${r.card_info || "UPI"}</span></td>
                        <td style="font-weight:700;">₹${Number(r.amount).toLocaleString()}</td>
                        <td>${r.deepfake_prob}%</td>
                        <td style="color:#64748B; font-size:12px;">${r.timestamp}</td>
                    </tr>`;
            });
        }
    }

    const amtInput = document.getElementById("amount");
    if (amtInput && amtInput.value.trim() !== "") {
        liveUpdateAmountAndRisk();
    }
    loadPortalCharts();
    loadAlerts();
}

async function loadPortalCharts() {
    if (IS_ADMIN_ROLE) return;
    try {
        const res = await fetch("/api/dashboard");
        const data = await res.json();
        const rows = data.rows || [];

        const hBal = document.getElementById("homeBalance");
        const hTot = document.getElementById("homeTotalTxns");
        const hApp = document.getElementById("homeApproved");
        const hBlk = document.getElementById("homeBlocked");
        if (hBal) hBal.innerText = "₹" + currentBalance.toLocaleString();
        if (hTot) hTot.innerText = data.total || 0;
        if (hApp) hApp.innerText = data.approved || 0;
        if (hBlk) hBlk.innerText = data.blocked || 0;

        updateSidebarCounters(rows);

        const appAmt = rows.filter(r => r.status.includes("Approved")).reduce((s, r) => s + Number(r.amount || 0), 0);
        const blkAmt = rows.filter(r => r.status.includes("Blocked") || r.status.includes("Flagged") || r.status.includes("Held")).reduce((s, r) => s + Number(r.amount || 0), 0);

        const pieData = [Math.max(0, currentBalance), appAmt, blkAmt];
        const hasAny = pieData.some(v => v > 0);

        renderChart("portalPieChart", {
            type: "doughnut",
            data: {
                labels: hasAny ? ["Available Balance", "Approved", "Blocked / Held"] : ["No Data"],
                datasets: [{
                    data: hasAny ? pieData : [1],
                    backgroundColor: hasAny ? ["#04294A", "#16A34A", "#DC2626"] : ["#E2E8F0"],
                    borderWidth: 2,
                    borderColor: "#FFFFFF"
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "62%",
                plugins: { legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11.5 } } } }
            }
        });

        const recent = rows.filter(r => !r.status.includes("Deposited")).slice(0, 8).reverse();
        const tLabels = recent.length ? recent.map(r => r.txn_id.replace("TXN-", "#")) : ["None"];
        const tRisk = recent.length ? recent.map(r => Number(r.deepfake_prob || 0)) : [0];
        const tAmt = recent.length ? recent.map(r => Math.round(Number(r.amount || 0) / 1000)) : [0];

        renderChart("portalTrendChart", {
            type: "line",
            data: {
                labels: tLabels,
                datasets: [
                    { label: "Risk (%)", data: tRisk, borderColor: "#DC2626", backgroundColor: "rgba(220, 38, 38, 0.10)", fill: true, tension: 0.35, borderWidth: 2 },
                    { label: "Amount (₹k)", data: tAmt, borderColor: "#16A34A", backgroundColor: "rgba(22, 163, 74, 0.08)", fill: true, tension: 0.35, borderWidth: 2 }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11.5 } } } },
                scales: { y: { beginAtZero: true } }
            }
        });
    } catch (e) {}
}

/* ================= BANK LINKING & DEPOSIT ================= */
async function sendBankOtp() {
    const errEl = document.getElementById("bankLinkErr");
    errEl.classList.add("hidden");
    const payload = {
        bank_name: document.getElementById("linkBankName").value,
        holder_name: document.getElementById("linkHolderName").value.trim(),
        account_no: document.getElementById("linkAccNo").value.trim(),
        confirm_account_no: document.getElementById("linkConfirmAccNo").value.trim(),
        ifsc_code: document.getElementById("linkIfscCode").value.trim()
    };
    const res = await fetch("/api/send_bank_otp", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const d = await res.json();
    if (d.ok) {
        document.getElementById("bankOtpPanel").classList.remove("hidden");
        document.getElementById("sendBankOtpBtn").innerText = "Resend OTP";
        document.getElementById("bankOtpToast").innerHTML = `<b>OTP:</b> ${d.demo_otp}`;
    } else {
        errEl.innerText = d.msg;
        errEl.classList.remove("hidden");
    }
}

async function verifyBankOtp() {
    const errEl = document.getElementById("bankLinkErr");
    errEl.classList.add("hidden");
    const otp = document.getElementById("bankOtpInput").value.trim();
    const res = await fetch("/api/verify_bank_otp", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ otp })
    });
    const d = await res.json();
    if (d.ok) {
        document.getElementById("bankOtpPanel").classList.add("hidden");
        await loadAccountInfo();
    } else {
        errEl.innerText = d.msg;
        errEl.classList.remove("hidden");
    }
}

async function unlinkBank() {
    const res = await fetch("/api/unlink_bank", { method: "POST" });
    const d = await res.json();
    if (d.redirect) window.location.href = d.redirect;
    else loadAccountInfo();
}

function toggleDepositBox() {
    document.getElementById("depositBox").classList.toggle("hidden");
    document.getElementById("depositMsg").classList.add("hidden");
}

async function depositFunds() {
    const amt = document.getElementById("depositAmt").value;
    const msgEl = document.getElementById("depositMsg");
    const res = await fetch("/api/deposit_money", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ amount: amt })
    });
    const d = await res.json();
    msgEl.classList.remove("hidden");
    if (d.ok) {
        msgEl.style.color = "#02762D";
        msgEl.innerHTML = `<b>✓ ${d.msg}</b>`;
        document.getElementById("depositAmt").value = "";
        playChime(true);
        await loadAccountInfo();
    } else {
        msgEl.style.color = "#DC2626";
        msgEl.innerHTML = `<b>${d.msg}</b>`;
    }
}

/* ================= SMART LIVENESS & PAYMENT ================= */
function randomizeLivenessChallenge() {
    const challenges = [
        { code: "blink", text: "Challenge: Blink both eyes during capture" },
        { code: "turn_head", text: "Challenge: Turn head slightly during capture" }
    ];
    const picked = challenges[Math.floor(Math.random() * challenges.length)];
    currentLivenessChallenge = picked.code;
    const el = document.getElementById("livenessChallengeText");
    if (el) el.innerText = picked.text;
}

function playChime(isSuccess) {
    try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const notes = isSuccess ? [523.25, 659.25, 783.99] : [300, 220];
        notes.forEach((freq, i) => {
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = "sine";
            osc.frequency.value = freq;
            gain.gain.setValueAtTime(0.07, ctx.currentTime + i * 0.11);
            gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + i * 0.11 + 0.32);
            osc.connect(gain); gain.connect(ctx.destination);
            osc.start(ctx.currentTime + i * 0.11);
            osc.stop(ctx.currentTime + i * 0.11 + 0.32);
        });
    } catch (e) {}
}

function buildRiskTagsHtml(rb) {
    if (!rb) return "";
    const tags = [
        `Face: ${rb.ai_component || 0}`,
        `Velocity: +${rb.velocity_risk || 0}`,
        `Travel: +${rb.travel_risk || 0}`,
        `Scam/BL: +${(rb.blacklist_risk || 0) + (rb.scam_risk || 0)}`,
        `Amt/Geo: +${(rb.amount_risk || 0) + (rb.geo_risk || 0)}`
    ];
    return tags.map(t => `<span class="risk-tag">${t}</span>`).join("");
}

function showPaymentModal(data, isBlocked) {
    const iconWrap = document.getElementById("modalIconWrap");
    const amtEl = document.getElementById("modalAmount");
    const titleEl = document.getElementById("modalTitle");
    const subEl = document.getElementById("modalSub");
    const metaEl = document.getElementById("modalMetaBox");
    const rbEl = document.getElementById("modalRiskBreakdown");

    if (!isBlocked) {
        iconWrap.className = "tick-wrap success";
        iconWrap.innerHTML = `<svg class="checkmark-svg" viewBox="0 0 52 52"><circle class="checkmark-circle" cx="26" cy="26" r="24"/><path class="checkmark-check" d="M14.1 27.2l7.1 7.2 16.7-16.8"/></svg>`;
        titleEl.innerText = "Payment Successful";
        titleEl.style.color = "#02762D";
        amtEl.style.color = "#02762D";
        subEl.innerText = data.recipient;
        playChime(true);
    } else {
        iconWrap.className = "tick-wrap danger";
        iconWrap.innerHTML = `<svg class="checkmark-svg" viewBox="0 0 52 52"><circle class="cross-circle" cx="26" cy="26" r="24"/><path class="cross-line" d="M16 16 36 36"/><path class="cross-line" d="M36 16 16 36"/></svg>`;
        titleEl.innerText = "Payment Blocked";
        titleEl.style.color = "#DC2626";
        amtEl.style.color = "#DC2626";
        subEl.innerText = data.status;
        playChime(false);
    }

    if (rbEl) rbEl.innerHTML = buildRiskTagsHtml(data.risk_breakdown);
    amtEl.innerText = "₹" + Number(data.amount).toLocaleString();
    metaEl.innerHTML = `
        <div style="display:flex; justify-content:space-between;"><span>Txn ID</span><b>${data.txn_id}</b></div>
        <div style="display:flex; justify-content:space-between;"><span>From</span><b>${data.sender_account}</b></div>
        <div style="display:flex; justify-content:space-between;"><span>Mode</span><b>${data.card_info}</b></div>
        <div style="display:flex; justify-content:space-between;"><span>Liveness</span><b>${data.liveness_status || "Upload"}</b></div>
        <div style="display:flex; justify-content:space-between;"><span>Balance</span><b>₹${Number(data.new_balance).toLocaleString()}</b></div>
        <div style="display:flex; justify-content:space-between;"><span>Status</span><b>${data.status}</b></div>
    `;
    document.getElementById("paymentStatusModal").classList.remove("hidden");
}

function closePaymentModal() {
    document.getElementById("paymentStatusModal").classList.add("hidden");
    document.getElementById("portalResultBox").classList.add("hidden");
    document.getElementById("otpPanel").classList.add("hidden");
}

function openXaiFromModal() {
    closePaymentModal();
    showTab("xai", "Audit / Inspection", "Inspection", "", document.getElementById("nav-xai"));
}

function togglePayFields() {
    const mode = document.getElementById("payMode").value;
    const isCard = mode.includes("Card");
    document.getElementById("cardSection").classList.toggle("hidden", !isCard);
    document.getElementById("upiSection").classList.toggle("hidden", isCard);
    schedulePrePaymentRisk();
}

function formatCard(el) {
    let v = el.value.replace(/\D/g, "").slice(0, 16);
    el.value = v.replace(/(.{4})/g, "$1 ").trim();
    const badge = document.getElementById("cardBrandBadge");
    if (v.startsWith("4")) badge.innerText = "Visa";
    else if (/^5[1-5]/.test(v)) badge.innerText = "Mastercard";
    else if (/^(60|65|81|82)/.test(v)) badge.innerText = "RuPay";
    else badge.innerText = "Card";

    const hint = document.getElementById("hintCard");
    if (!hint) return;
    el.classList.remove("is-valid", "is-invalid");
    hint.classList.remove("hint-ok", "hint-err");
    if (!v) { hint.innerText = ""; return; }
    if (v.length === 16 && luhnValidJS(v)) {
        el.classList.add("is-valid");
        hint.classList.add("hint-ok");
        hint.innerText = `✓ ${badge.innerText}`;
    } else {
        el.classList.add("is-invalid");
        hint.classList.add("hint-err");
        hint.innerText = v.length < 16 ? `${v.length}/16 digits` : "Invalid card";
    }
}

function setCaptureMode(mode) {
    document.getElementById("btnUploadMode").classList.toggle("active", mode === "upload");
    document.getElementById("btnCamMode").classList.toggle("active", mode === "webcam");
    document.getElementById("uploadBox").classList.toggle("hidden", mode !== "upload");
    document.getElementById("webcamBox").classList.toggle("hidden", mode !== "webcam");
    if (mode === "webcam") {
        randomizeLivenessChallenge();
    } else {
        livenessBlob2 = null;
        if (camStream) { camStream.getTracks().forEach(t => t.stop()); camStream = null; }
    }
}

function previewUploadedFile(event) {
    const file = event.target.files[0];
    if (!file) return;
    selectedBlob = file;
    livenessBlob2 = null;
    document.getElementById("facePreview").src = URL.createObjectURL(file);
    document.getElementById("previewContainer").classList.remove("hidden");
}

async function startCamera() {
    try {
        camStream = await navigator.mediaDevices.getUserMedia({ video: true });
        document.getElementById("webcamVideo").srcObject = camStream;
    } catch (e) { alert("Camera error: " + e.message); }
}

function captureLiveLiveness() {
    const video = document.getElementById("webcamVideo");
    if (!video.srcObject) { alert("Start camera first."); return; }
    const badge = document.getElementById("livenessStatusBadge");
    const btn = document.getElementById("btnCaptureLive");
    const canvas = document.getElementById("webcamCanvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;

    canvas.getContext("2d").drawImage(video, 0, 0);
    canvas.toBlob(blob1 => {
        selectedBlob = blob1;
        document.getElementById("facePreview").src = URL.createObjectURL(blob1);
        document.getElementById("previewContainer").classList.remove("hidden");
        badge.className = "live-hint hint-info";
        badge.innerText = currentLivenessChallenge === "turn_head"
            ? "Frame 1 captured! Turn head slightly now..."
            : "Frame 1 captured! Blink both eyes now...";
        btn.disabled = true;

        setTimeout(() => {
            canvas.getContext("2d").drawImage(video, 0, 0);
            canvas.toBlob(blob2 => {
                livenessBlob2 = blob2;
                document.getElementById("facePreview").src = URL.createObjectURL(blob2);
                badge.className = "live-hint hint-ok";
                badge.innerText = "✓ Liveness capture ready";
                btn.disabled = false;
            }, "image/jpeg");
        }, 1600);
    }, "image/jpeg");
}

function moveOtp(el, idx) {
    const boxes = document.querySelectorAll(".otp-box");
    if (el.value.length === 1 && idx < 5) boxes[idx + 1].focus();
}

function startOtpTimer() {
    if (otpCountdown) clearInterval(otpCountdown);
    let sec = 59;
    otpCountdown = setInterval(() => {
        document.getElementById("otpTimerText").innerText = `0:${sec < 10 ? "0" + sec : sec}`;
        sec--;
        if (sec < 0) clearInterval(otpCountdown);
    }, 1000);
}

async function verifyPayment() {
    const errBox = document.getElementById("validationErrBox");
    errBox.classList.add("hidden");

    const mode = document.getElementById("payMode").value;
    if (!mode) {
        errBox.innerText = "Select payment method.";
        errBox.classList.remove("hidden");
        return;
    }

    const isCard = mode.includes("Card");
    const recipientVal = isCard ? document.getElementById("cardHolder").value.trim() : document.getElementById("recipient").value.trim();
    const amtVal = document.getElementById("amount").value.trim();
    const regionVal = document.getElementById("region").value;
    const txPin = document.getElementById("payTxPin").value.trim();

    if (!recipientVal) {
        errBox.innerText = isCard ? "Enter payee name." : "Enter recipient UPI ID.";
        errBox.classList.remove("hidden");
        return;
    }
    if (!amtVal || Number(amtVal) < 10) {
        errBox.innerText = "Enter amount (min ₹10).";
        errBox.classList.remove("hidden");
        return;
    }
    if (!regionVal) {
        errBox.innerText = "Select region.";
        errBox.classList.remove("hidden");
        return;
    }
    if (!/^\d{4}$/.test(txPin)) {
        errBox.innerText = "Enter 4-digit PIN.";
        errBox.classList.remove("hidden");
        return;
    }
    if (!selectedBlob) {
        errBox.innerText = "Upload or capture face image.";
        errBox.classList.remove("hidden");
        return;
    }

    document.getElementById("loadingBox").classList.remove("hidden");
    document.getElementById("scanLaserBar").classList.remove("hidden");
    document.getElementById("otpPanel").classList.add("hidden");
    document.getElementById("portalResultBox").classList.add("hidden");

    const fd = new FormData();
    fd.append("tx_pin", txPin);
    fd.append("pay_mode", mode);
    fd.append("recipient", recipientVal);
    fd.append("card_number", document.getElementById("cardNumber").value);
    fd.append("card_expiry", document.getElementById("cardExpiry").value);
    fd.append("card_cvv", document.getElementById("cardCvv").value);
    fd.append("amount", amtVal);
    fd.append("region", regionVal);
    fd.append("image", selectedBlob, "face.jpg");
    if (livenessBlob2) {
        fd.append("liveness_frame2", livenessBlob2, "face_live2.jpg");
        fd.append("liveness_challenge", currentLivenessChallenge);
    }

    const res = await fetch("/api/verify", { method: "POST", body: fd });
    if (res.status === 403) {
        window.location.href = "/login";
        return;
    }
    const data = await res.json();
    document.getElementById("loadingBox").classList.add("hidden");
    document.getElementById("scanLaserBar").classList.add("hidden");

    if (!data.ok) {
        errBox.innerText = data.msg;
        errBox.classList.remove("hidden");
        return;
    }

    document.getElementById("payTxPin").value = "";
    lastVerifyData = data;
    updateXaiTab(data);
    await loadAccountInfo();

    const pill = document.getElementById("verifyStatusPill");
    if (data.verdict === "blocked") {
        pill.className = "badge-danger";
        pill.innerHTML = `<span class="status-dot"></span>Blocked`;
        showPaymentModal(data, true);
    } else if (data.require_otp) {
        pill.className = "badge-warn";
        pill.innerHTML = `<span class="status-dot"></span>OTP Required`;
        document.querySelectorAll(".otp-box").forEach(b => b.value = "");
        document.getElementById("payOtpToast").innerHTML = `<b>OTP:</b> <b style="font-size:15px;">${data.demo_otp}</b>`;
        document.getElementById("otpPanel").classList.remove("hidden");
        startOtpTimer();
    } else {
        pill.className = "badge-success";
        pill.innerHTML = `<span class="status-dot"></span>Verified`;
        showPaymentModal(data, false);
    }
}

async function resendPayOtp() {
    if (!lastVerifyData) return;
    const res = await fetch("/api/resend_pay_otp", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ txn_id: lastVerifyData.txn_id })
    });
    const data = await res.json();
    if (data.ok) {
        document.getElementById("payOtpToast").innerHTML = `<b>OTP:</b> <b style="font-size:15px;">${data.demo_otp}</b>`;
        startOtpTimer();
    }
}

async function confirmOtp() {
    const otp = Array.from(document.querySelectorAll(".otp-box")).map(b => b.value).join("");
    const res = await fetch("/api/verify_otp", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ txn_id: lastVerifyData.txn_id, otp })
    });
    const data = await res.json();
    if (data.ok) {
        document.getElementById("otpPanel").classList.add("hidden");
        const pill = document.getElementById("verifyStatusPill");
        pill.className = "badge-success";
        pill.innerHTML = `<span class="status-dot"></span>Verified`;
        lastVerifyData.status = "Approved (Face + OTP)";
        lastVerifyData.new_balance = data.new_balance;
        await loadAccountInfo();
        showPaymentModal(lastVerifyData, false);
    } else { alert(data.msg); }
}

function updateXaiTab(d) {
    if (IS_ADMIN_ROLE) return;
    document.getElementById("xaiEmpty").classList.add("hidden");
    document.getElementById("xaiContent").classList.remove("hidden");
    document.getElementById("xaiPred").innerText = d.prediction;
    document.getElementById("xaiAuth").innerText = d.auth_pct + "%";
    document.getElementById("xaiFraud").innerText = d.fraud_pct + "%";
    document.getElementById("xaiRisk").innerText = d.risk_score + "/100";
    document.getElementById("xaiOrigImg").src = document.getElementById("facePreview").src;
    document.getElementById("xaiHeatmapImg").src = d.heatmap;
    const reasons = (d.risk_breakdown?.reasons || []).join(" • ");
    document.getElementById("xaiMetaDetails").innerHTML = `
        <b>Txn ID:</b> ${d.txn_id}<br>
        <b>Time:</b> ${d.time}<br>
        <b>From:</b> ${d.sender_account}<br>
        <b>To:</b> ${d.recipient}<br>
        <b>Mode:</b> ${d.card_info}<br>
        <b>Liveness:</b> ${d.liveness_status}<br>
        <b>Amount:</b> ₹${d.amount.toLocaleString()} (${d.region})<br>
        <b>Flags:</b> ${reasons}<br>
        <b>Status:</b> <b>${d.status}</b>
    `;
    const rbBox = document.getElementById("xaiRiskBreakdown");
    if (rbBox) rbBox.innerHTML = buildRiskTagsHtml(d.risk_breakdown);
}

function downloadReceipt() {
    if (!lastVerifyData) return;
    const d = lastVerifyData;
    const isOk = !d.status.includes("Blocked") && !d.status.includes("Flagged");
    const win = window.open("", "_blank", "width=520,height=640");
    if (win) {
        win.document.write(`
            <html><head><title>${d.txn_id}</title>
            <style>body{font-family:Segoe UI,sans-serif;padding:28px;color:#0F172A;background:#F4F7FA;}
            .box{background:#fff;border:1px solid #E2E8F0;border-radius:14px;padding:24px;max-width:420px;margin:auto;}
            .tag{display:inline-block;padding:4px 12px;border-radius:20px;font-size:12px;font-weight:700;color:#fff;background:${isOk ? "#16A34A" : "#DC2626"};}
            .row{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #F1F5F9;font-size:13px;}
            button{margin-top:18px;width:100%;padding:10px;background:#04294A;color:#fff;border:none;border-radius:8px;font-weight:600;cursor:pointer;}
            @media print{button{display:none;}}</style></head><body>
            <div class="box">
                <h2 style="margin:0 0 8px;">Receipt</h2>
                <span class="tag">${d.status}</span>
                <h1 style="margin:14px 0;">₹${Number(d.amount).toLocaleString()}</h1>
                <div class="row"><span>Txn ID</span><b>${d.txn_id}</b></div>
                <div class="row"><span>Time</span><b>${d.time}</b></div>
                <div class="row"><span>From</span><b>${d.sender_account}</b></div>
                <div class="row"><span>To</span><b>${d.recipient}</b></div>
                <div class="row"><span>Mode</span><b>${d.card_info}</b></div>
                <div class="row"><span>Balance</span><b>₹${Number(d.new_balance).toLocaleString()}</b></div>
                <button onclick="window.print()">Print</button>
            </div></body></html>
        `);
        win.document.close();
    }
}

/* ================= 1-CLICK AI INVESTIGATION REPORT ================= */
async function openAiTxnReport(txnId) {
    try {
        const res = await fetch(`/api/txn_report/${encodeURIComponent(txnId)}`);
        const d = await res.json();
        if (!d.ok) {
            alert(d.msg || "Unable to load report.");
            return;
        }
        lastAiReport = d;

        const badge = document.getElementById("aiReportVerdictBadge");
        badge.innerText = d.verdict_label;
        badge.className = d.verdict_label.includes("BLOCKED")
            ? "badge-danger"
            : (d.verdict_label.includes("HOLD") ? "badge-warn" : "badge-success");

        document.getElementById("aiReportSummary").innerText = d.summary;
        document.getElementById("aiReportMeta").innerHTML = `
            <div style="display:flex; justify-content:space-between;"><span>Txn ID</span><b>${d.txn_id}</b></div>
            <div style="display:flex; justify-content:space-between;"><span>User</span><b>${d.username}</b></div>
            <div style="display:flex; justify-content:space-between;"><span>Recipient</span><b>${d.recipient}</b></div>
            <div style="display:flex; justify-content:space-between;"><span>Amount</span><b>₹${Number(d.amount).toLocaleString()} (${d.region})</b></div>
            <div style="display:flex; justify-content:space-between;"><span>Deepfake / Risk</span><b>${d.deepfake_prob}% / ${d.risk_score}/100</b></div>
        `;
        document.getElementById("aiReportFindings").innerHTML = (d.findings || []).map(f => `<li>${f}</li>`).join("");
        document.getElementById("aiReportRecommendation").innerHTML = `<b>Recommendation:</b> ${d.recommendation}`;
        document.getElementById("aiReportModal").classList.remove("hidden");
    } catch (e) {
        alert("Failed to load AI report.");
    }
}

function closeAiReportModal() {
    document.getElementById("aiReportModal").classList.add("hidden");
}

function printAiReport() {
    if (!lastAiReport) return;
    const d = lastAiReport;
    const win = window.open("", "_blank", "width=560,height=680");
    if (!win) return;
    const items = (d.findings || []).map(f => `<li>${f}</li>`).join("");
    win.document.write(`
        <html><head><title>AI Report - ${d.txn_id}</title>
        <style>body{font-family:Segoe UI,sans-serif;padding:28px;color:#0F172A;background:#F4F7FA;}
        .box{background:#fff;border:1px solid #E2E8F0;border-radius:14px;padding:24px;max-width:480px;margin:auto;}
        .row{display:flex;justify-content:space-between;padding:7px 0;border-bottom:1px solid #F1F5F9;font-size:13px;}
        ul{margin:10px 0 14px 18px;font-size:13px;line-height:1.6;}
        button{margin-top:16px;width:100%;padding:10px;background:#04294A;color:#fff;border:none;border-radius:8px;font-weight:600;cursor:pointer;}
        @media print{button{display:none;}}</style></head><body>
        <div class="box">
            <h2 style="margin:0 0 6px;">AI Investigation Report</h2>
            <p style="font-size:12px;color:#64748B;margin-bottom:14px;">${d.verdict_label} • ${d.timestamp}</p>
            <p style="font-size:13px;margin-bottom:12px;">${d.summary}</p>
            <div class="row"><span>Txn ID</span><b>${d.txn_id}</b></div>
            <div class="row"><span>Account</span><b>${d.sender_account}</b></div>
            <div class="row"><span>Recipient</span><b>${d.recipient}</b></div>
            <div class="row"><span>Amount</span><b>₹${Number(d.amount).toLocaleString()}</b></div>
            <div class="row"><span>Deepfake / Risk</span><b>${d.deepfake_prob}% / ${d.risk_score}/100</b></div>
            <h4 style="margin:14px 0 4px;">Findings</h4>
            <ul>${items}</ul>
            <p style="font-size:12.5px;background:#EFF6FF;padding:10px;border-radius:8px;"><b>Recommendation:</b> ${d.recommendation}</p>
            <button onclick="window.print()">Print Report</button>
        </div></body></html>
    `);
    win.document.close();
}

/* ================= VOICE ASSISTANT ================= */
function startVoiceInput(inputId, btnId, isFloating) {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
        alert("Voice input requires Chrome or Edge browser.");
        return;
    }
    const btn = document.getElementById(btnId);
    const inp = document.getElementById(inputId);
    const recognition = new SpeechRec();
    recognition.lang = "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    if (btn) btn.classList.add("listening");
    if (inp) inp.placeholder = "Listening...";

    recognition.onresult = (event) => {
        const transcript = event.results[0][0].transcript;
        if (inp) inp.value = transcript;
        if (isFloating) sendFloatingBot();
        else sendChat();
    };
    recognition.onerror = () => {
        if (btn) btn.classList.remove("listening");
        if (inp) inp.placeholder = IS_ADMIN_ROLE ? "Ask about users, stats..." : "Ask or say Send 5000 to name@okaxis...";
    };
    recognition.onend = () => {
        if (btn) btn.classList.remove("listening");
        if (inp) inp.placeholder = IS_ADMIN_ROLE ? "Ask about users, stats..." : "Ask or say Send 5000 to name@okaxis...";
    };
    recognition.start();
}

function handleAssistantAction(action) {
    if (IS_ADMIN_ROLE || !action || action.type !== "prefill_payment") return;
    showTab("portal", "Portal / Payments", "Payments", "", document.getElementById("nav-portal"));
    setTimeout(() => {
        const modeEl = document.getElementById("payMode");
        if (modeEl) {
            modeEl.value = "IMPS / UPI Instant Transfer";
            togglePayFields();
        }
        if (action.recipient) {
            const recEl = document.getElementById("recipient");
            if (recEl) {
                recEl.value = action.recipient;
                liveValidateUpi();
            }
        }
        if (action.amount) {
            const amtEl = document.getElementById("amount");
            if (amtEl) {
                amtEl.value = action.amount;
                liveUpdateAmountAndRisk();
            }
        }
        if (action.region) {
            const regEl = document.getElementById("region");
            if (regEl) regEl.value = action.region;
        }
        runPrePaymentRisk();
    }, 280);
}

async function loadIncidentContext() {
    const res = await fetch("/api/dashboard");
    const data = await res.json();
    const badgeBox = document.getElementById("copilotIncidentBadge");
    const detBox = document.getElementById("copilotIncidentDetails");
    if (!data.rows || data.rows.length === 0) {
        badgeBox.innerHTML = `<span class="badge-neutral">Empty</span>`;
        detBox.innerHTML = "No transactions.";
        return;
    }
    const last = data.rows[0];
    badgeBox.innerHTML = getStatusBadgeHtml(last.status);
    detBox.innerHTML = `<b>Txn:</b> #${last.txn_id}<br><b>User:</b> ${last.username}<br><b>From:</b> ${last.sender_account || "Bank"}<br><b>To:</b> ${last.recipient}<br><b>Amount:</b> ₹${last.amount.toLocaleString()}<br><b>Time:</b> ${last.timestamp}`;
}

async function sendChat(quickText = null) {
    const input = document.getElementById("chatInput");
    const query = quickText || input.value.trim();
    if (!query) return;
    if (!quickText) input.value = "";
    const box = document.getElementById("chatMessages");
    box.innerHTML += `<div class="chat-user">${query}</div>`;
    box.scrollTop = box.scrollHeight;
    const res = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query }) });
    const data = await res.json();
    box.innerHTML += `<div class="chat-bot">${data.reply}</div>`;
    box.scrollTop = box.scrollHeight;
    if (data.action) handleAssistantAction(data.action);
}

/* ================= ADMIN USERS & MONITORING ================= */
function setUserFilter(filterVal, btn) {
    currentUserFilter = filterVal;
    document.querySelectorAll(".usr-pill").forEach(p => p.classList.remove("active"));
    if (btn) btn.classList.add("active");
    filterUsersTable();
}

function filterUsersTable() {
    const tbody = document.getElementById("adminUsersBody");
    if (!tbody) return;
    const q = (document.getElementById("userSearchInput")?.value || "").toLowerCase().trim();

    const filtered = allUsersList.filter(u => {
        const matchQ = !q ||
            (u.username || "").toLowerCase().includes(q) ||
            (u.full_name || "").toLowerCase().includes(q) ||
            (u.email || "").toLowerCase().includes(q) ||
            (u.phone || "").toLowerCase().includes(q);
        const matchFilter =
            currentUserFilter === "ALL" ||
            (currentUserFilter === "NEW" && u.is_new_today) ||
            (currentUserFilter === "ACTIVE" && !u.is_frozen) ||
            (currentUserFilter === "SUSPENDED" && u.is_frozen);
        return matchQ && matchFilter;
    });

    tbody.innerHTML = "";
    if (!filtered.length) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:#64748B; padding:24px;">No matching users.</td></tr>`;
        return;
    }

    filtered.forEach(u => {
        const initials = (u.username || "US").slice(0, 2).toUpperCase();
        const stBadge = u.is_frozen
            ? `<span class="badge-danger"><span class="status-dot"></span>Suspended</span>`
            : `<span class="badge-success"><span class="status-dot"></span>Active</span>`;
        const newTag = u.is_new_today ? `<span class="badge-warn" style="margin-left:6px; padding:2px 7px; font-size:10px;">NEW</span>` : "";
        const actBtn = u.role === "admin"
            ? `<span class="badge-neutral">Admin</span>`
            : `<button type="button" class="${u.is_frozen ? "btn-success-sm" : "btn-danger-sm"}" onclick="adminToggleFreeze('${u.username}')">${u.is_frozen ? "Reactivate" : "Suspend"}</button>`;

        tbody.innerHTML += `
            <tr>
                <td>
                    <div class="cell-with-avatar">
                        <div class="row-avatar">${initials}</div>
                        <div>
                            <div class="row-title">${u.username}${newTag}</div>
                            <div class="row-sub">Joined: ${u.created_at}</div>
                        </div>
                    </div>
                </td>
                <td><div>${u.email}</div><div class="row-sub">${u.phone}</div></td>
                <td><div>${u.bank_acc}</div><div class="row-sub">KYC: ${u.kyc_verified ? "Verified" : "Pending"}</div></td>
                <td style="font-weight:700;">₹${u.balance.toLocaleString()}</td>
                <td>
                    <span class="badge-success">${u.success_count} OK</span>
                    <span class="badge-danger" style="margin-left:4px;">${u.failed_count} Fail</span>
                </td>
                <td>${stBadge}</td>
                <td>${actBtn}</td>
            </tr>`;
    });
}

function renderAdminHome(data) {
    if (!IS_ADMIN_ROLE) return;
    const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.innerText = val; };

    setTxt("admTotalUsersKpi", data.total_users || 0);
    setTxt("homeTotalTxns", data.total || 0);
    setTxt("homeApproved", data.approved || 0);
    setTxt("homeBlocked", data.blocked || 0);
    setTxt("admProtectedBadge", `₹${Number(data.saved_amt || 0).toLocaleString()} Protected`);

    const transfers = (data.rows || []).filter(r => !r.status.includes("Deposited"));
    const heldCnt = transfers.filter(r => r.status.includes("Held")).length;
    const blockedCnt = Math.max(0, (data.blocked || 0) - heldCnt);
    const hasData = (data.approved || 0) + (data.blocked || 0) > 0;

    renderChart("portalPieChart", {
        type: "doughnut",
        data: {
            labels: hasData ? ["Success (Approved)", "Failed / Blocked", "Pending OTP"] : ["No Data"],
            datasets: [{
                data: hasData ? [data.approved || 0, blockedCnt, heldCnt] : [1],
                backgroundColor: hasData ? ["#16A34A", "#DC2626", "#F59E0B"] : ["#E2E8F0"],
                borderWidth: 2, borderColor: "#FFFFFF"
            }]
        },
        options: { responsive: true, maintainAspectRatio: false, cutout: "60%", plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } } }
    });

    const users = (data.users_summary || []).filter(u => u.role !== "admin").slice(0, 6);
    renderChart("admHomeUserChart", {
        type: "bar",
        data: {
            labels: users.length ? users.map(u => u.username) : ["No Users"],
            datasets: [
                { label: "Success (₹)", data: users.length ? users.map(u => u.approved_amt) : [0], backgroundColor: "#16A34A", borderRadius: 6 },
                { label: "Failed / Blocked (₹)", data: users.length ? users.map(u => u.blocked_amt) : [0], backgroundColor: "#DC2626", borderRadius: 6 }
            ]
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } }, scales: { y: { beginAtZero: true } } }
    });

    const recBody = document.getElementById("admRecentBody");
    if (recBody) {
        recBody.innerHTML = "";
        const slice = transfers.slice(0, 6);
        if (!slice.length) {
            recBody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:#64748B; padding:20px;">No platform transactions yet.</td></tr>`;
        } else {
            slice.forEach(r => {
                let btns = `<button type="button" class="btn-outline" style="padding:4px 8px; font-size:11px;" onclick="openAiTxnReport('${r.txn_id}')">AI Report</button>`;
                if (r.status.includes("Held") || r.status.includes("Flagged") || r.status === "Blocked (Deepfake)") {
                    btns += `<button type="button" class="btn-success-sm" onclick="adminReviewTxn('${r.txn_id}', 'approve')">Approve</button><button type="button" class="btn-danger-sm" onclick="adminReviewTxn('${r.txn_id}', 'reject')">Reject</button>`;
                }
                recBody.innerHTML += `
                    <tr>
                        <td style="font-weight:600;">#${r.txn_id}</td>
                        <td><div class="row-title">${r.username} → ${r.recipient}</div><div class="row-sub">${r.card_info || r.pay_mode}</div></td>
                        <td>${getStatusBadgeHtml(r.status)}</td>
                        <td style="font-weight:700;">₹${Number(r.amount).toLocaleString()}</td>
                        <td><span class="badge-neutral">${r.deepfake_prob}%</span></td>
                        <td style="font-size:12px; color:#64748B;">${r.timestamp}</td>
                        <td><div style="display:flex; gap:5px;">${btns}</div></td>
                    </tr>`;
            });
        }
    }

    const uHomeBody = document.getElementById("admHomeUsersBody");
    if (uHomeBody) {
        uHomeBody.innerHTML = "";
        const uSlice = (data.users_summary || []).slice(0, 5);
        uSlice.forEach(u => {
            const stBadge = u.is_frozen
                ? `<span class="badge-danger"><span class="status-dot"></span>Suspended</span>`
                : `<span class="badge-success"><span class="status-dot"></span>Active</span>`;
            const actBtn = u.role === "admin"
                ? `<span class="badge-neutral">Admin</span>`
                : `<button type="button" class="${u.is_frozen ? "btn-success-sm" : "btn-danger-sm"}" onclick="adminToggleFreeze('${u.username}')">${u.is_frozen ? "Reactivate" : "Suspend"}</button>`;
            uHomeBody.innerHTML += `
                <tr>
                    <td><b>${u.username}</b>${u.is_new_today ? ' <span class="badge-warn" style="padding:2px 6px;font-size:10px;">NEW</span>' : ''}</td>
                    <td style="font-size:12px; color:#64748B;">${u.created_at}</td>
                    <td><div>${u.bank_acc}</div><div class="row-sub">KYC: ${u.kyc_verified ? "Verified" : "Pending"}</div></td>
                    <td><span class="badge-success">${u.success_count} OK</span> <span class="badge-danger">${u.failed_count} Fail</span></td>
                    <td>${stBadge}</td>
                    <td>${actBtn}</td>
                </tr>`;
        });
    }
}

async function adminToggleFreeze(username) {
    const res = await fetch("/api/admin/toggle_freeze", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username })
    });
    const d = await res.json();
    alert(d.msg);
    if (d.ok) await loadDashboard();
}

async function adminReviewTxn(txn_id, decision) {
    const res = await fetch("/api/admin/review_txn", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ txn_id, decision })
    });
    const d = await res.json();
    alert(d.msg);
    if (d.ok) {
        await loadDashboard();
        await loadAlerts();
    }
}

/* ================= BATCH, ANALYTICS & AUDIT ================= */
async function runBatchScan(fromFile) {
    const fd = new FormData();
    if (fromFile) {
        const f = document.getElementById("csvInput").files[0];
        if (!f) return;
        fd.append("csv_file", f);
    }
    const res = await fetch("/api/batch_scan", { method: "POST", body: fd });
    const data = await res.json();
    if (!data.ok) return;
    document.getElementById("batchTotal").innerText = data.total;
    document.getElementById("batchSafe").innerText = data.safe;
    document.getElementById("batchFlagged").innerText = data.flagged_count;
    const tbody = document.getElementById("batchTableBody");
    tbody.innerHTML = "";
    data.flagged_rows.forEach(r => {
        tbody.innerHTML += `<tr><td><b>${r.txn_id}</b></td><td>₹${r.amount.toLocaleString()}</td><td>${r.recipient}</td><td>${r.time}</td><td>${r.prob}%</td><td><span class="badge-danger"><span class="status-dot"></span>${r.verdict}</span></td></tr>`;
    });
    document.getElementById("batchFlaggedCard").classList.remove("hidden");
}

function drawAnalyticsCharts(data) {
    const rows = data.rows || [];
    const transfers = rows.filter(r => !r.status.includes("Deposited"));

    const appCnt = transfers.filter(r => r.status.includes("Approved")).length;
    const blkCnt = transfers.filter(r => r.status.includes("Blocked") || r.status.includes("Flagged")).length;
    const heldCnt = transfers.filter(r => r.status.includes("Held")).length;
    const depCnt = rows.filter(r => r.status.includes("Deposited")).length;
    const vSum = appCnt + blkCnt + heldCnt + depCnt;

    renderChart("statusPieChart", {
        type: "doughnut",
        data: {
            labels: vSum ? ["Approved", "Blocked", "Pending OTP", "Deposits"] : ["No Data"],
            datasets: [{
                data: vSum ? [appCnt, blkCnt, heldCnt, depCnt] : [1],
                backgroundColor: vSum ? ["#16A34A", "#DC2626", "#F59E0B", "#2563EB"] : ["#E2E8F0"],
                borderWidth: 2, borderColor: "#FFFFFF"
            }]
        },
        options: { responsive: true, maintainAspectRatio: false, cutout: "58%", plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } } }
    });

    const modeCounts = {};
    rows.forEach(r => {
        const m = (r.pay_mode || "Other").replace("Credit / Debit Card + Biometric", "Card").replace("IMPS / UPI Instant Transfer", "UPI / IMPS");
        modeCounts[m] = (modeCounts[m] || 0) + 1;
    });
    const mLabels = Object.keys(modeCounts);
    renderChart("modePieChart", {
        type: "pie",
        data: {
            labels: mLabels.length ? mLabels : ["No Data"],
            datasets: [{
                data: mLabels.length ? Object.values(modeCounts) : [1],
                backgroundColor: mLabels.length ? ["#04294A", "#0EA5E9", "#8B5CF6", "#16A34A", "#F59E0B"] : ["#E2E8F0"],
                borderWidth: 2, borderColor: "#FFFFFF"
            }]
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } } }
    });

    const timeline = transfers.slice(0, 12).reverse();
    renderChart("riskTrendChart", {
        type: "line",
        data: {
            labels: timeline.length ? timeline.map(r => r.txn_id.replace("TXN-", "#")) : ["None"],
            datasets: [
                { label: "Deepfake (%)", data: timeline.length ? timeline.map(r => Number(r.deepfake_prob || 0)) : [0], borderColor: "#DC2626", backgroundColor: "rgba(220, 38, 38, 0.12)", fill: true, tension: 0.35 },
                { label: "Risk Score", data: timeline.length ? timeline.map(r => Number(r.risk_score || 0)) : [0], borderColor: "#F59E0B", backgroundColor: "rgba(245, 158, 11, 0.08)", fill: true, tension: 0.35 }
            ]
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } }, scales: { y: { beginAtZero: true, max: 100 } } }
    });

    const regVol = {};
    transfers.forEach(r => {
        const reg = r.region || "India";
        regVol[reg] = (regVol[reg] || 0) + Number(r.amount || 0);
    });
    const rLabels = Object.keys(regVol);
    renderChart("regionBarChart", {
        type: "bar",
        data: {
            labels: rLabels.length ? rLabels : ["India"],
            datasets: [{ label: "Volume (₹)", data: rLabels.length ? Object.values(regVol) : [0], backgroundColor: ["#04294A", "#2563EB", "#16A34A", "#F59E0B", "#8B5CF6", "#DC2626"], borderRadius: 6 }]
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } }, scales: { y: { beginAtZero: true } } }
    });
}

function updateSidebarCounters(rows) {
    const total = rows.length;
    const app = rows.filter(r => r.status.includes("Approved")).length;
    const held = rows.filter(r => r.status.includes("Held")).length;
    const dep = rows.filter(r => r.status.includes("Deposited")).length;

    const sTot = document.getElementById("sideTotalPill");
    if (sTot) sTot.innerText = total;

    const pAll = document.getElementById("pillCntAll");
    const pApp = document.getElementById("pillCntApproved");
    const pBlk = document.getElementById("pillCntBlocked");
    const pHld = document.getElementById("pillCntHeld");
    const pDep = document.getElementById("pillCntDep");
    if (pAll) pAll.innerText = total;
    if (pApp) pApp.innerText = app;
    if (pBlk) pBlk.innerText = rows.filter(r => r.status.includes("Blocked") || r.status.includes("Flagged")).length;
    if (pHld) pHld.innerText = held;
    if (pDep) pDep.innerText = dep;
}

function setAuditFilter(statusVal, btn) {
    const sel = document.getElementById("auditStatusFilter");
    if (sel) sel.value = statusVal;
    document.querySelectorAll("#tab-batch .filter-pill").forEach(p => p.classList.remove("active"));
    if (btn) btn.classList.add("active");
    auditPage = 1;
    filterAuditTable();
}

function resetAuditPageAndFilter() {
    auditPage = 1;
    filterAuditTable();
}

function changeAuditPage(delta) {
    const totalPages = Math.max(1, Math.ceil(filteredAuditRows.length / auditPageSize));
    auditPage = Math.min(totalPages, Math.max(1, auditPage + delta));
    renderAuditRows();
}

function renderAuditRows() {
    const tbody = document.getElementById("txnTableBody");
    const pageInfo = document.getElementById("auditPageInfo");
    const prevBtn = document.getElementById("auditPrevBtn");
    const nextBtn = document.getElementById("auditNextBtn");
    if (!tbody) return;

    tbody.innerHTML = "";
    const total = filteredAuditRows.length;
    if (!total) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:#64748B; padding:24px;">No matching records.</td></tr>`;
        if (pageInfo) pageInfo.innerText = "0 records";
        if (prevBtn) prevBtn.disabled = true;
        if (nextBtn) nextBtn.disabled = true;
        return;
    }

    const totalPages = Math.ceil(total / auditPageSize);
    if (auditPage > totalPages) auditPage = totalPages;
    const start = (auditPage - 1) * auditPageSize;
    const slice = filteredAuditRows.slice(start, start + auditPageSize);

    slice.forEach(r => {
        const initials = (r.recipient || "TX").slice(0, 2).toUpperCase();
        let adminBtns = "";
        if (isCurrentAdmin && (r.status.includes("Held") || r.status.includes("Flagged") || r.status === "Blocked (Deepfake)")) {
            adminBtns = `<button type="button" class="btn-success-sm" onclick="adminReviewTxn('${r.txn_id}', 'approve')">Approve</button><button type="button" class="btn-danger-sm" onclick="adminReviewTxn('${r.txn_id}', 'reject')">Reject</button>`;
        }
        const actionHtml = `<div style="display:flex; gap:5px; align-items:center;"><button type="button" class="btn-outline" style="padding:4px 9px; font-size:11.5px;" onclick="openAiTxnReport('${r.txn_id}')">AI Report</button>${adminBtns}</div>`;

        tbody.innerHTML += `
            <tr>
                <td style="font-weight:600; color:#334155;">#${r.txn_id}</td>
                <td>
                    <div class="cell-with-avatar">
                        <div class="row-avatar">${initials}</div>
                        <div>
                            <div class="row-title">${r.recipient}</div>
                            <div class="row-sub">${r.card_info || r.pay_mode} • ${r.timestamp}</div>
                        </div>
                    </div>
                </td>
                <td>${getStatusBadgeHtml(r.status)}</td>
                <td style="font-weight:700;">₹${Number(r.amount).toLocaleString()}</td>
                <td>
                    <div class="row-title">${r.username}</div>
                    <div class="row-sub">${r.sender_account || "Bank"}</div>
                </td>
                <td><span class="badge-neutral">${r.deepfake_prob}%</span></td>
                <td>${actionHtml}</td>
            </tr>`;
    });

    if (pageInfo) pageInfo.innerText = `${start + 1}-${Math.min(start + auditPageSize, total)} of ${total} (Page ${auditPage}/${totalPages})`;
    if (prevBtn) prevBtn.disabled = auditPage <= 1;
    if (nextBtn) nextBtn.disabled = auditPage >= totalPages;
}

function filterAuditTable() {
    const q = (document.getElementById("auditSearchInput")?.value || "").toLowerCase().trim();
    const statusFilter = document.getElementById("auditStatusFilter")?.value || "ALL";
    filteredAuditRows = allAuditRows.filter(r => {
        const matchText = !q ||
            (r.txn_id || "").toLowerCase().includes(q) ||
            (r.username || "").toLowerCase().includes(q) ||
            (r.recipient || "").toLowerCase().includes(q) ||
            (r.sender_account || "").toLowerCase().includes(q);
        const matchStatus = statusFilter === "ALL" ||
            (statusFilter === "Blocked"
                ? ((r.status || "").includes("Blocked") || (r.status || "").includes("Flagged"))
                : (r.status || "").includes(statusFilter));
        return matchText && matchStatus;
    });
    renderAuditRows();
}

async function loadDashboard() {
    const res = await fetch("/api/dashboard");
    const data = await res.json();
    isCurrentAdmin = Boolean(data.is_admin);
    const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.innerText = val; };

    setTxt("kpiTotal", data.total);
    setTxt("kpiApproved", data.approved);
    setTxt("kpiBlocked", data.blocked);
    setTxt("kpiSaved", "₹" + Number(data.saved_amt || 0).toLocaleString());

    if (data.is_admin) {
        allUsersList = data.users_summary || [];
        setTxt("sideUsersPill", data.total_users || 0);
        setTxt("usrKpiTotal", data.total_users || 0);
        setTxt("usrKpiNew", data.new_users_today || 0);
        setTxt("usrKpiActive", data.active_users || 0);
        setTxt("usrKpiSuspended", data.suspended_users || 0);

        setTxt("usrCntAll", data.total_users || 0);
        setTxt("usrCntNew", data.new_users_today || 0);
        setTxt("usrCntActive", data.active_users || 0);
        setTxt("usrCntSusp", data.suspended_users || 0);

        filterUsersTable();
        renderAdminHome(data);
    }

    allAuditRows = data.rows || [];
    updateSidebarCounters(allAuditRows);
    filterAuditTable();
    drawAnalyticsCharts(data);
}

/* ================= SETTINGS (ADMIN) ================= */
async function loadSettings() {
    if (!IS_ADMIN_ROLE) return;
    const res = await fetch("/api/settings");
    const s = await res.json();
    if (!document.getElementById("cfgCutoff")) return;
    document.getElementById("cfgCutoff").value = s.cutoff;
    document.getElementById("cutoffBadge").innerText = s.cutoff + "%";
    document.getElementById("cfgFreeze").checked = s.auto_freeze;
    document.getElementById("cfgOtp").checked = s.otp_enabled;
    document.getElementById("cfgGradcam").checked = s.gradcam_enabled;
    document.getElementById("cfgAlerts").checked = s.instant_alerts;
    document.getElementById("cfgProvider").value = s.llm_provider;
    document.getElementById("cfgApiKey").value = s.api_key;
    document.getElementById("copilotProviderBadge").innerText = s.llm_provider;
}

async function saveSettings() {
    const payload = {
        cutoff: document.getElementById("cfgCutoff").value,
        auto_freeze: document.getElementById("cfgFreeze").checked,
        otp_enabled: document.getElementById("cfgOtp").checked,
        gradcam_enabled: document.getElementById("cfgGradcam").checked,
        instant_alerts: document.getElementById("cfgAlerts").checked,
        llm_provider: document.getElementById("cfgProvider").value,
        api_key: document.getElementById("cfgApiKey").value
    };
    const res = await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const data = await res.json();
    const msg = document.getElementById("configMsg");
    msg.className = data.ok ? "alert-box-success" : "alert-box-danger";
    msg.innerText = data.msg;
    msg.classList.remove("hidden");
    if (data.ok) {
        document.getElementById("copilotProviderBadge").innerText = payload.llm_provider;
    }
}

function resetSettings() {
    document.getElementById("cfgCutoff").value = 50;
    document.getElementById("cutoffBadge").innerText = "50%";
    document.getElementById("cfgFreeze").checked = true;
    document.getElementById("cfgOtp").checked = true;
    document.getElementById("cfgGradcam").checked = true;
    document.getElementById("cfgAlerts").checked = true;
    document.getElementById("cfgProvider").value = "Local Free Copilot";
    document.getElementById("cfgApiKey").value = "";
    saveSettings();
}

/* ================= GRAPH ZOOM & FLOATING ASSISTANT ================= */
function openGraphZoom(src, title) {
    document.getElementById("zoomGraphImg").src = src;
    document.getElementById("zoomGraphTitle").innerText = title;
    document.getElementById("graphZoomModal").classList.remove("hidden");
}

function closeGraphZoom() {
    document.getElementById("graphZoomModal").classList.add("hidden");
}

function toggleBotWidget() {
    const popup = document.getElementById("botWidget");
    if (!popup) return;
    popup.classList.toggle("hidden");
    if (!popup.classList.contains("hidden")) {
        document.getElementById("floatingBotInput")?.focus();
    }
}

async function sendFloatingBot(quickText = null) {
    const input = document.getElementById("floatingBotInput");
    const query = quickText || (input ? input.value.trim() : "");
    if (!query) return;
    if (!quickText && input) input.value = "";

    const box = document.getElementById("floatingBotMessages");
    box.innerHTML += `<div class="chat-user">${query}</div>`;
    const loadId = "botLoad_" + Date.now();
    box.innerHTML += `<div class="chat-bot" id="${loadId}">...</div>`;
    box.scrollTop = box.scrollHeight;

    try {
        const res = await fetch("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ query })
        });
        const data = await res.json();
        const loadEl = document.getElementById(loadId);
        if (loadEl) loadEl.innerText = data.reply;
        if (data.action) handleAssistantAction(data.action);
    } catch (e) {
        const loadEl = document.getElementById(loadId);
        if (loadEl) loadEl.innerText = "Connection error.";
    }
    box.scrollTop = box.scrollHeight;
}

if (IS_ADMIN_ROLE) {
    loadDashboard();
    loadSettings();
} else {
    loadAccountInfo();
}
loadAlerts();