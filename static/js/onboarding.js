let obFaceBlob = null;
let obStream = null;
let obTimer = null;

function setFieldState(inputId, hintId, ok, msg) {
    const inp = document.getElementById(inputId);
    const hint = document.getElementById(hintId);
    if (!inp || !hint) return;
    inp.classList.remove("is-valid", "is-invalid");
    hint.classList.remove("hint-ok", "hint-err", "hint-info");
    if (ok === null) {
        hint.innerText = msg || "";
        return;
    }
    inp.classList.add(ok ? "is-valid" : "is-invalid");
    hint.classList.add(ok ? "hint-ok" : "hint-err");
    hint.innerText = msg;
}

function liveCheckName() {
    const v = document.getElementById("kycFullName").value.trim();
    if (!v) return setFieldState("kycFullName", "hintName", null, "");
    if (/^[a-zA-Z\s.]{3,60}$/.test(v)) {
        setFieldState("kycFullName", "hintName", true, "✓ Valid legal name");
        const holder = document.getElementById("obHolderName");
        if (holder && !holder.value) holder.value = v;
    } else {
        setFieldState("kycFullName", "hintName", false, "✗ Enter 3+ letters only (no digits)");
    }
}

function liveCheckDob() {
    const v = document.getElementById("kycDob").value;
    if (!v) return setFieldState("kycDob", "hintDob", null, "");
    const dob = new Date(v);
    const today = new Date();
    let age = today.getFullYear() - dob.getFullYear();
    const m = today.getMonth() - dob.getMonth();
    if (m < 0 || (m === 0 && today.getDate() < dob.getDate())) age--;
    if (age >= 18 && age <= 100) {
        setFieldState("kycDob", "hintDob", true, `✓ Age: ${age} yrs (Eligible)`);
    } else {
        setFieldState("kycDob", "hintDob", false, `✗ Age ${age} yrs — Must be 18+`);
    }
}

function liveCheckPan() {
    const inp = document.getElementById("kycPan");
    inp.value = inp.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
    const v = inp.value;
    if (!v) return setFieldState("kycPan", "hintPan", null, "");
    if (/^[A-Z]{5}[0-9]{4}[A-Z]$/.test(v)) {
        const typeLabel = v[3] === "P" ? "Individual" : "Verified";
        setFieldState("kycPan", "hintPan", true, `✓ Valid PAN (${typeLabel})`);
    } else {
        setFieldState("kycPan", "hintPan", false, `Format: ABCDE1234F (${v.length}/10)`);
    }
}

function liveCheckCity() {
    const v = document.getElementById("kycCity").value.trim();
    if (!v) return setFieldState("kycCity", "hintCity", null, "");
    if (v.length >= 2) setFieldState("kycCity", "hintCity", true, "✓ Location valid");
    else setFieldState("kycCity", "hintCity", false, "✗ Enter city/state");
}

function liveCheckPin() {
    const p1 = document.getElementById("kycPin").value.replace(/\D/g, "");
    const p2 = document.getElementById("kycConfirmPin").value.replace(/\D/g, "");
    document.getElementById("kycPin").value = p1;
    document.getElementById("kycConfirmPin").value = p2;
    const weak = new Set(["0000", "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888", "9999", "1234", "4321", "1212"]);

    if (!p1) setFieldState("kycPin", "hintPin", null, "");
    else if (p1.length < 4) setFieldState("kycPin", "hintPin", false, `Enter 4 digits (${p1.length}/4)`);
    else if (weak.has(p1)) setFieldState("kycPin", "hintPin", false, "✗ Weak PIN (avoid 1234 / 0000)");
    else setFieldState("kycPin", "hintPin", true, "✓ Strong 4-digit PIN");

    if (!p2) setFieldState("kycConfirmPin", "hintConfirmPin", null, "");
    else if (p1 === p2 && p2.length === 4) setFieldState("kycConfirmPin", "hintConfirmPin", true, "✓ PINs match");
    else setFieldState("kycConfirmPin", "hintConfirmPin", false, "✗ PINs do not match");
}

function liveCheckIfsc() {
    const inp = document.getElementById("obIfsc");
    inp.value = inp.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
    const v = inp.value;
    if (!v) return setFieldState("obIfsc", "hintIfsc", null, "");

    const bankMap = {
        HDFC: "HDFC Bank",
        SBIN: "State Bank of India",
        ICIC: "ICICI Bank",
        UTIB: "Axis Bank",
        KKBK: "Kotak Mahindra Bank",
        UBIN: "Union Bank of India",
        BARB: "Bank of Baroda",
        CNRB: "Canara Bank",
        PUNB: "Punjab National Bank"
    };
    const prefix = v.slice(0, 4);
    if (bankMap[prefix]) {
        document.getElementById("obBankName").value = bankMap[prefix];
        document.getElementById("hintBankSelect").innerText = `✓ Auto-detected: ${bankMap[prefix]}`;
    }

    if (/^[A-Z]{4}0[A-Z0-9]{6}$/.test(v)) {
        const bName = bankMap[prefix] || `${prefix} Bank`;
        setFieldState("obIfsc", "hintIfsc", true, `✓ Verified ${bName} • Branch ${v.slice(5)}`);
    } else {
        setFieldState("obIfsc", "hintIfsc", false, `Format: HDFC0001204 (${v.length}/11)`);
    }
}

function liveCheckHolder() {
    const v = document.getElementById("obHolderName").value.trim();
    if (!v) return setFieldState("obHolderName", "hintHolder", null, "");
    if (v.length >= 3) setFieldState("obHolderName", "hintHolder", true, "✓ Valid holder name");
    else setFieldState("obHolderName", "hintHolder", false, "✗ Minimum 3 characters");
}

function liveCheckAcc() {
    const a1 = document.getElementById("obAccNo").value.replace(/\D/g, "");
    const a2 = document.getElementById("obConfirmAccNo").value.replace(/\D/g, "");
    document.getElementById("obAccNo").value = a1;
    document.getElementById("obConfirmAccNo").value = a2;

    if (!a1) setFieldState("obAccNo", "hintAcc", null, "");
    else if (a1.length >= 9 && a1.length <= 18) setFieldState("obAccNo", "hintAcc", true, `✓ Valid length (${a1.length} digits)`);
    else setFieldState("obAccNo", "hintAcc", false, `Must be 9-18 digits (${a1.length})`);

    if (!a2) setFieldState("obConfirmAccNo", "hintConfirmAcc", null, "");
    else if (a1 === a2 && a2.length >= 9) setFieldState("obConfirmAccNo", "hintConfirmAcc", true, "✓ Account numbers match");
    else setFieldState("obConfirmAccNo", "hintConfirmAcc", false, "✗ Account numbers do not match");
}

function showObAlert(type, msg) {
    const el = document.getElementById("obAlert");
    el.className = "alert-box " + (type === "ok" ? "alert-ok" : "alert-err");
    el.innerText = msg;
    el.classList.remove("hidden");
}

function clearObAlert() {
    document.getElementById("obAlert").classList.add("hidden");
}

function goToStep(step) {
    clearObAlert();
    [1, 2, 3].forEach(n => {
        document.getElementById("step" + n + "Card").classList.toggle("hidden", n !== step);
        const ind = document.getElementById("ind" + n);
        ind.classList.remove("active", "done");
        if (n < step) ind.classList.add("done");
        else if (n === step) ind.classList.add("active");
    });
}

async function submitStep1() {
    clearObAlert();
    const payload = {
        full_name: document.getElementById("kycFullName").value.trim(),
        dob: document.getElementById("kycDob").value.trim(),
        pan: document.getElementById("kycPan").value.trim(),
        city: document.getElementById("kycCity").value.trim(),
        tx_pin: document.getElementById("kycPin").value.trim(),
        confirm_pin: document.getElementById("kycConfirmPin").value.trim()
    };
    const res = await fetch("/api/onboarding/kyc_details", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const d = await res.json();
    if (d.ok) {
        goToStep(2);
        showObAlert("ok", d.msg);
    } else {
        showObAlert("err", d.msg);
    }
}

function setObCaptureMode(mode) {
    document.getElementById("obBtnUpload").classList.toggle("active", mode === "upload");
    document.getElementById("obBtnCam").classList.toggle("active", mode === "webcam");
    document.getElementById("obUploadBox").classList.toggle("hidden", mode !== "upload");
    document.getElementById("obWebcamBox").classList.toggle("hidden", mode !== "webcam");
    if (mode === "upload" && obStream) {
        obStream.getTracks().forEach(t => t.stop());
        obStream = null;
    }
}

function previewObFace(event) {
    const file = event.target.files[0];
    if (!file) return;
    obFaceBlob = file;
    document.getElementById("obFacePreview").src = URL.createObjectURL(file);
    document.getElementById("obPreviewWrap").classList.remove("hidden");
    document.getElementById("chkFace").innerText = "✓ Image Loaded";
}

async function startObCam() {
    try {
        obStream = await navigator.mediaDevices.getUserMedia({ video: true });
        document.getElementById("obWebcamVideo").srcObject = obStream;
    } catch (e) {
        showObAlert("err", "Unable to access webcam: " + e.message);
    }
}

function captureObCam() {
    const video = document.getElementById("obWebcamVideo");
    if (!video.srcObject) {
        showObAlert("err", "Click 'Start Camera' first!");
        return;
    }
    const canvas = document.getElementById("obWebcamCanvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    canvas.toBlob(blob => {
        obFaceBlob = blob;
        document.getElementById("obFacePreview").src = URL.createObjectURL(blob);
        document.getElementById("obPreviewWrap").classList.remove("hidden");
        document.getElementById("chkFace").innerText = "✓ Webcam Captured";
    }, "image/jpeg");
}

async function submitStep2() {
    clearObAlert();
    if (!obFaceBlob) {
        showObAlert("err", "Please upload or capture your selfie first!");
        return;
    }
    document.getElementById("obScanLine").classList.remove("hidden");
    document.getElementById("obStep2Btn").disabled = true;
    document.getElementById("obStep2Btn").innerText = "Scanning Face with OpenCV & GAN...";
    document.getElementById("chkFace").innerText = "🔄 Checking Face...";
    document.getElementById("chkGan").innerText = "🔄 Running GAN Guard...";

    try {
        const fd = new FormData();
        fd.append("image", obFaceBlob, "kyc_face.jpg");

        const res = await fetch("/api/onboarding/kyc_face", { method: "POST", body: fd });
        const d = await res.json();

        document.getElementById("obScanLine").classList.add("hidden");
        document.getElementById("obStep2Btn").disabled = false;
        document.getElementById("obStep2Btn").innerText = "Verify Face with GAN Guard & Continue →";

        if (d.ok) {
            document.getElementById("chkFace").innerText = "✓ Face Verified";
            document.getElementById("chkGan").innerText = `✓ ${d.auth_pct}% Genuine`;
            document.getElementById("chkEmbed").innerText = "✓ Biometric Saved";
            if (obStream) {
                obStream.getTracks().forEach(t => t.stop());
                obStream = null;
            }
            goToStep(3);
            showObAlert("ok", d.msg);
        } else {
            document.getElementById("chkGan").innerText = "✗ Blocked";
            showObAlert("err", d.msg);
        }
    } catch (e) {
        document.getElementById("obScanLine").classList.add("hidden");
        document.getElementById("obStep2Btn").disabled = false;
        document.getElementById("obStep2Btn").innerText = "Verify Face with GAN Guard & Continue →";
        showObAlert("err", "Network or server error during face verification.");
    }
}

function startObOtpCountdown() {
    if (obTimer) clearInterval(obTimer);
    let sec = 60;
    obTimer = setInterval(() => {
        document.getElementById("obOtpTimer").innerText = `Expires in 0:${sec < 10 ? "0" + sec : sec}`;
        sec--;
        if (sec < 0) {
            clearInterval(obTimer);
            document.getElementById("obOtpTimer").innerText = "OTP Expired";
        }
    }, 1000);
}

async function sendOnboardBankOtp() {
    clearObAlert();
    const payload = {
        bank_name: document.getElementById("obBankName").value,
        holder_name: document.getElementById("obHolderName").value.trim(),
        account_no: document.getElementById("obAccNo").value.trim(),
        confirm_account_no: document.getElementById("obConfirmAccNo").value.trim(),
        ifsc_code: document.getElementById("obIfsc").value.trim()
    };
    const res = await fetch("/api/onboarding/send_bank_otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const d = await res.json();
    if (d.ok) {
        document.getElementById("obOtpPanel").classList.remove("hidden");
        document.getElementById("obSendOtpBtn").innerText = "🔄 Resend Bank OTP";
        document.getElementById("obOtpToast").innerHTML = `📩 <b>SMS & Email Alert:</b> ${d.msg}. Your OTP is: <b style="font-size:15px;">${d.demo_otp}</b>`;
        startObOtpCountdown();
    } else {
        showObAlert("err", d.msg);
    }
}

async function verifyOnboardBankOtp() {
    clearObAlert();
    const otp = document.getElementById("obOtpInput").value.trim();
    const res = await fetch("/api/onboarding/verify_bank_otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ otp })
    });
    const d = await res.json();
    if (d.ok) {
        if (obTimer) clearInterval(obTimer);
        showObAlert("ok", d.msg);
        setTimeout(() => {
            window.location.href = d.redirect || "/";
        }, 650);
    } else {
        showObAlert("err", d.msg);
    }
}

document.addEventListener("DOMContentLoaded", () => {
    const wrapper = document.getElementById("onboardingWrapper");
    const initStep = Number(wrapper ? wrapper.dataset.initialStep : 1);
    goToStep(initStep);
});
function openGraphZoom(src, title) {
    document.getElementById("zoomGraphImg").src = src;
    document.getElementById("zoomGraphTitle").innerText = title;
    document.getElementById("graphZoomModal").classList.remove("hidden");
}

function closeGraphZoom() {
    document.getElementById("graphZoomModal").classList.add("hidden");
}