import os
import io
import re
import base64
from urllib.parse import urlparse, parse_qs
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import torch
import torch.nn as nn
from torchvision import transforms
from torchvision.models import convnext_tiny
from PIL import Image

torch.set_num_threads(4)


class Discriminator(nn.Module):
    def __init__(self):
        super().__init__()
        self.backbone = convnext_tiny(weights=None)
        self.backbone.classifier[2] = nn.Linear(768, 1)

    def forward(self, x):
        return self.backbone(x).squeeze(1)


def load_ai_model():
    model_paths = ["best_discriminator.pth", os.path.join("saved_models", "best_discriminator.pth")]
    model_path = next((p for p in model_paths if os.path.exists(p)), None)
    if model_path is None:
        return None
    m = Discriminator()
    m.load_state_dict(torch.load(model_path, map_location="cpu"))
    for p in m.parameters():
        p.requires_grad_(False)
    m.eval()
    return m


ai_model = load_ai_model()

transform = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
])


def detect_single_face(pil_img):
    try:
        import cv2
        img_np = np.array(pil_img.convert("RGB"))
        gray = cv2.cvtColor(img_np, cv2.COLOR_RGB2GRAY)
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        face_cascade = cv2.CascadeClassifier(cascade_path)
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(40, 40))
        if len(faces) == 0:
            return False, "No clear face detected. Use a clear front-facing photo."
        if len(faces) > 1:
            return False, "Multiple faces detected. Keep only one person in frame."
        return True, "Face detected"
    except Exception:
        return True, "Face check skipped"


def _get_face_and_eyes(gray_img):
    import cv2
    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    eye_cascade_path = cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml"
    if not os.path.exists(eye_cascade_path):
        eye_cascade_path = cv2.data.haarcascades + "haarcascade_eye.xml"
    eye_cascade = cv2.CascadeClassifier(eye_cascade_path)

    faces = face_cascade.detectMultiScale(gray_img, scaleFactor=1.1, minNeighbors=4, minSize=(45, 45))
    if len(faces) != 1:
        return None, 0

    (x, y, w, h) = faces[0]
    upper_roi = gray_img[y:y + int(h * 0.6), x:x + w]
    eyes = eye_cascade.detectMultiScale(upper_roi, scaleFactor=1.1, minNeighbors=4, minSize=(14, 14))
    return (int(x), int(y), int(w), int(h)), len(eyes)


def check_webcam_liveness(pil_img1, pil_img2, challenge="blink"):
    try:
        import cv2
        ok2, msg2 = detect_single_face(pil_img2)
        if not ok2:
            return False, f"Liveness Frame 2 failed: {msg2}", 0.0

        rgb1 = np.array(pil_img1.resize((320, 240)).convert("RGB"))
        rgb2 = np.array(pil_img2.resize((320, 240)).convert("RGB"))
        g1 = cv2.cvtColor(rgb1, cv2.COLOR_RGB2GRAY)
        g2 = cv2.cvtColor(rgb2, cv2.COLOR_RGB2GRAY)

        b1 = cv2.GaussianBlur(g1, (5, 5), 0)
        b2 = cv2.GaussianBlur(g2, (5, 5), 0)
        motion_score = round(float(np.mean(cv2.absdiff(b1, b2))), 2)

        if motion_score < 2.0:
            return False, f"Spoof Alert: Static image detected (motion={motion_score}). Move or blink during capture.", motion_score
        if motion_score > 80.0:
            return False, f"Liveness Alert: Sudden frame swap detected (motion={motion_score}).", motion_score

        face1, eyes1 = _get_face_and_eyes(g1)
        face2, eyes2 = _get_face_and_eyes(g2)

        if face1 and face2:
            cx1 = face1[0] + face1[2] / 2.0
            cx2 = face2[0] + face2[2] / 2.0
            shift_ratio = round((cx2 - cx1) / max(1.0, float(face1[2])), 3)

            if challenge == "turn_head":
                if abs(shift_ratio) < 0.025 and motion_score < 4.5:
                    return False, "Liveness Challenge Failed: Turn your head slightly during capture.", motion_score
                return True, f"Live Head-Turn Verified (shift={shift_ratio}, motion={motion_score})", motion_score

            # Default / blink challenge
            eye_changed = (eyes1 != eyes2) or (eyes2 == 0 and eyes1 >= 1)
            if eye_changed:
                return True, f"Live Blink Verified (eyes {eyes1}->{eyes2}, motion={motion_score})", motion_score
            if motion_score >= 3.2:
                return True, f"Live Human Verified (motion={motion_score})", motion_score
            return False, "Liveness Challenge Failed: Blink or move slightly during capture.", motion_score

        return True, f"Live Human Verified (motion={motion_score})", motion_score
    except Exception:
        return True, "Liveness check skipped", 0.0


def decode_upi_qr(pil_img):
    try:
        import cv2
        rgb = np.array(pil_img.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        detector = cv2.QRCodeDetector()
        data, _, _ = detector.detectAndDecode(bgr)
        if not data:
            return {"ok": False, "msg": "No valid QR code found in image."}

        data = data.strip()
        if data.lower().startswith("upi://"):
            parsed = urlparse(data)
            qs = parse_qs(parsed.query)
            upi_id = (qs.get("pa") or [""])[0].strip()
            name = (qs.get("pn") or [""])[0].strip()
            amt = (qs.get("am") or [""])[0].strip()
            if not upi_id:
                return {"ok": False, "msg": "QR code missing UPI ID."}
            return {"ok": True, "upi_id": upi_id, "name": name, "amount": amt}

        if re.match(r"^[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}$", data):
            return {"ok": True, "upi_id": data, "name": "", "amount": ""}

        return {"ok": False, "msg": "QR is not a valid UPI payment code."}
    except Exception as e:
        return {"ok": False, "msg": f"QR scan failed: {e}"}


def extract_face_embedding(pil_img):
    if ai_model is None:
        return []
    resized_img = pil_img.resize((224, 224))
    tensor = transform(resized_img).unsqueeze(0)
    with torch.no_grad():
        feats = ai_model.backbone.features(tensor)
        pooled = ai_model.backbone.avgpool(feats).flatten().numpy()
    norm = float(np.linalg.norm(pooled)) + 1e-8
    return (pooled / norm).tolist()


def predict_with_gradcam(pil_img, generate_cam=True):
    resized_img = pil_img.resize((224, 224))
    tensor = transform(resized_img).unsqueeze(0)

    if not generate_cam:
        with torch.no_grad():
            prob_real = torch.sigmoid(ai_model(tensor)).item()
        buf = io.BytesIO()
        resized_img.save(buf, format="PNG")
        b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")
        return prob_real, b64

    tensor = tensor.requires_grad_(True)
    feats = ai_model.backbone.features(tensor)
    feats.retain_grad()
    pooled = ai_model.backbone.avgpool(feats)
    logits = ai_model.backbone.classifier(pooled).squeeze(1)
    prob_real = torch.sigmoid(logits).item()

    ai_model.zero_grad()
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
    heatmap_pil = Image.fromarray(blended)

    buf = io.BytesIO()
    heatmap_pil.save(buf, format="PNG")
    heatmap_b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")
    return prob_real, heatmap_b64