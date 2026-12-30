let forgotTimer = null;

function showAlert(type, msg) {
    const box = document.getElementById("authMsg");
    box.className = "alert-msg " + (type === "ok" ? "alert-ok" : "alert-err");
    box.innerText = msg;
}

function switchAuthTab(mode) {
    document.getElementById("tabLoginBtn").classList.toggle("active", mode === "login");
    document.getElementById("tabRegBtn").classList.toggle("active", mode === "register");
    document.getElementById("loginFields").classList.toggle("hidden", mode !== "login");
    document.getElementById("registerFields").classList.toggle("hidden", mode !== "register");
    document.getElementById("forgotFields").classList.add("hidden");
    document.getElementById("authMsg").className = "alert-msg";
}

function openForgotMode(event) {
    if (event) event.preventDefault();
    document.getElementById("tabLoginBtn").classList.remove("active");
    document.getElementById("tabRegBtn").classList.remove("active");
    document.getElementById("loginFields").classList.add("hidden");
    document.getElementById("registerFields").classList.add("hidden");
    document.getElementById("forgotFields").classList.remove("hidden");
    document.getElementById("forgotOtpSection").classList.add("hidden");
    document.getElementById("sendForgotOtpBtn").innerText = "Send Reset OTP →";
    document.getElementById("authMsg").className = "alert-msg";

    const typedUser = document.getElementById("loginUser").value.trim();
    if (typedUser) document.getElementById("forgotUserOrEmail").value = typedUser;
}

function startForgotCountdown() {
    if (forgotTimer) clearInterval(forgotTimer);
    let sec = 120;
    forgotTimer = setInterval(() => {
        const m = Math.floor(sec / 60);
        const s = sec % 60;
        document.getElementById("forgotOtpTimer").innerText = `Expires in ${m}:${s < 10 ? "0" + s : s}`;
        sec--;
        if (sec < 0) {
            clearInterval(forgotTimer);
            document.getElementById("forgotOtpTimer").innerText = "OTP Expired";
        }
    }, 1000);
}

function liveCheckResetPw() {
    const p1 = document.getElementById("forgotNewPass").value;
    const p2 = document.getElementById("forgotConfirmPass").value;
    const h1 = document.getElementById("hintForgotPass");
    const h2 = document.getElementById("hintForgotConfirm");

    if (!p1) { h1.innerText = ""; h1.className = "hint-text"; }
    else if (p1.length >= 6) { h1.innerText = "✓ Strong length"; h1.className = "hint-text hint-ok"; }
    else { h1.innerText = `Min 6 chars (${p1.length}/6)`; h1.className = "hint-text hint-err"; }

    if (!p2) { h2.innerText = ""; h2.className = "hint-text"; }
    else if (p1 === p2 && p2.length >= 6) { h2.innerText = "✓ Passwords match"; h2.className = "hint-text hint-ok"; }
    else { h2.innerText = "✗ Does not match"; h2.className = "hint-text hint-err"; }
}

async function sendForgotOtp() {
    const identifier = document.getElementById("forgotUserOrEmail").value.trim();
    const res = await fetch("/api/forgot_send_otp", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier })
    });
    const data = await res.json();
    if (data.ok) {
        document.getElementById("authMsg").className = "alert-msg";
        document.getElementById("forgotOtpSection").classList.remove("hidden");
        document.getElementById("sendForgotOtpBtn").innerText = "Resend Reset OTP →";
        document.getElementById("forgotOtpToast").innerHTML = `<b>SMS & Email Alert:</b> ${data.msg}. Your OTP is: <b style="font-size:15px; color:#04294a;">${data.demo_otp}</b>`;
        startForgotCountdown();
    } else {
        showAlert("err", data.msg);
    }
}

async function forgotResetPassword() {
    const otp = document.getElementById("forgotOtpInput").value.trim();
    const new_password = document.getElementById("forgotNewPass").value.trim();
    const confirm_password = document.getElementById("forgotConfirmPass").value.trim();

    const res = await fetch("/api/forgot_reset_password", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ otp, new_password, confirm_password })
    });
    const data = await res.json();
    if (data.ok) {
        if (forgotTimer) clearInterval(forgotTimer);
        switchAuthTab("login");
        if (data.username) document.getElementById("loginUser").value = data.username;
        document.getElementById("loginPass").value = "";
        showAlert("ok", data.msg);
    } else {
        showAlert("err", data.msg);
    }
}

function fillDemo(u, p) {
    switchAuthTab("login");
    document.getElementById("loginUser").value = u;
    document.getElementById("loginPass").value = p;
}

async function submitLogin() {
    const username = document.getElementById("loginUser").value.trim();
    const password = document.getElementById("loginPass").value.trim();
    const res = await fetch("/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "login", username, password })
    });
    const data = await res.json();
    if (data.ok) window.location.href = data.redirect || "/";
    else showAlert("err", data.msg);
}

async function sendRegOtp() {
    const payload = {
        username: document.getElementById("regUser").value.trim(),
        phone: document.getElementById("regPhone").value.trim(),
        email: document.getElementById("regEmail").value.trim(),
        password: document.getElementById("regPass").value.trim()
    };
    const res = await fetch("/api/send_reg_otp", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (data.ok) {
        document.getElementById("authMsg").className = "alert-msg";
        document.getElementById("regOtpSection").classList.remove("hidden");
        document.getElementById("sendRegOtpBtn").innerText = "Resend OTP →";
        const toast = document.getElementById("regOtpToast");
        toast.innerHTML = `<b>SMS & Email Alert:</b> ${data.msg}. Your OTP is: <b style="font-size:15px; color:#04294a;">${data.demo_otp}</b>`;
    } else {
        showAlert("err", data.msg);
    }
}

async function verifyRegOtp() {
    const otp = document.getElementById("regOtpInput").value.trim();
    const res = await fetch("/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "verify_reg_otp", otp })
    });
    const data = await res.json();
    if (data.ok) {
        showAlert("ok", data.msg);
        setTimeout(() => {
            window.location.href = data.redirect || "/onboarding";
        }, 650);
    } else {
        showAlert("err", data.msg);
    }
}