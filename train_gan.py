import os
import random
import time
import kagglehub
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from PIL import Image
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score, confusion_matrix, roc_curve
import torch
import torch.nn as nn
import torch.nn.functional as F
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from torchvision import transforms
from torchvision.models import convnext_tiny, ConvNeXt_Tiny_Weights

start_time = time.time()
random.seed(42)
torch.manual_seed(42)

path = kagglehub.dataset_download("xhlulu/140k-real-and-fake-faces")
base_dir = os.path.join(path, "real_vs_fake", "real-vs-fake")

IMG_SIZE = 224
BATCH_SIZE = 64

train_transform = transforms.Compose([
    transforms.Resize((IMG_SIZE, IMG_SIZE)),
    transforms.RandomHorizontalFlip(p=0.5),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
])

test_transform = transforms.Compose([
    transforms.Resize((IMG_SIZE, IMG_SIZE)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
])

class FaceDataset(Dataset):
    def __init__(self, real_dir, fake_dir, max_per_class=5000, transform=None):
        self.samples = []
        self.transform = transform
        for f in os.listdir(real_dir)[:max_per_class]:
            self.samples.append((os.path.join(real_dir, f), 1.0))
        for f in os.listdir(fake_dir)[:max_per_class]:
            self.samples.append((os.path.join(fake_dir, f), 0.0))
        random.shuffle(self.samples)

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        img_path, label = self.samples[idx]
        img = Image.open(img_path).convert("RGB")
        if self.transform:
            img = self.transform(img)
        return img, torch.tensor(label, dtype=torch.float32)

train_dataset = FaceDataset(os.path.join(base_dir, "train", "real"), os.path.join(base_dir, "train", "fake"), max_per_class=5000, transform=train_transform)
test_dataset = FaceDataset(os.path.join(base_dir, "valid", "real"), os.path.join(base_dir, "valid", "fake"), max_per_class=1000, transform=test_transform)

train_loader = DataLoader(train_dataset, batch_size=BATCH_SIZE, shuffle=True, num_workers=2, pin_memory=True)
test_loader = DataLoader(test_dataset, batch_size=BATCH_SIZE, shuffle=False, num_workers=2, pin_memory=True)

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

class Generator(nn.Module):
    def __init__(self, z_dim=100):
        super().__init__()
        self.net = nn.Sequential(
            nn.ConvTranspose2d(z_dim, 512, 4, 1, 0, bias=False), nn.BatchNorm2d(512), nn.ReLU(True),
            nn.ConvTranspose2d(512, 256, 4, 2, 1, bias=False), nn.BatchNorm2d(256), nn.ReLU(True),
            nn.ConvTranspose2d(256, 128, 4, 2, 1, bias=False), nn.BatchNorm2d(128), nn.ReLU(True),
            nn.ConvTranspose2d(128, 64, 4, 2, 1, bias=False), nn.BatchNorm2d(64), nn.ReLU(True),
            nn.ConvTranspose2d(64, 32, 4, 2, 1, bias=False), nn.BatchNorm2d(32), nn.ReLU(True),
            nn.ConvTranspose2d(32, 3, 4, 2, 1, bias=False), nn.Tanh()
        )

    def forward(self, z):
        return self.net(z)

class Discriminator(nn.Module):
    def __init__(self):
        super().__init__()
        self.backbone = convnext_tiny(weights=ConvNeXt_Tiny_Weights.DEFAULT)
        self.backbone.classifier[2] = nn.Linear(768, 1)

    def forward(self, x):
        return self.backbone(x).squeeze(1)

G = Generator().to(device)
D = Discriminator().to(device)

EPOCHS = 6
criterion = nn.BCEWithLogitsLoss()
opt_G = optim.Adam(G.parameters(), lr=0.0002, betas=(0.5, 0.999))
opt_D = optim.AdamW(D.parameters(), lr=0.0001, weight_decay=1e-4)
scheduler_D = optim.lr_scheduler.CosineAnnealingLR(opt_D, T_max=EPOCHS)

scaler_D = torch.amp.GradScaler('cuda')
scaler_G = torch.amp.GradScaler('cuda')

def pgd_attack(model, images, labels, alpha=0.02):
    model.eval()
    adv_images = images.clone().detach().requires_grad_(True)
    with torch.amp.autocast('cuda'):
        loss = criterion(model(adv_images), labels)
    grad = torch.autograd.grad(loss, adv_images)[0]
    adv_images = torch.clamp(adv_images.detach() + alpha * grad.sign(), min=-2.2, max=2.7)
    model.train()
    return adv_images

history = {"d_loss": [], "g_loss": [], "train_acc": [], "val_acc": []}
best_acc = 0.0

for epoch in range(EPOCHS):
    D.train()
    G.train()
    running_d_loss, running_g_loss = 0.0, 0.0
    train_correct, train_total = 0, 0

    for imgs, labels in train_loader:
        imgs, labels = imgs.to(device), labels.to(device)
        k = min(8, len(imgs))

        opt_D.zero_grad()
        adv_imgs = pgd_attack(D, imgs[:k], labels[:k])
        g_fakes = F.interpolate(G(torch.randn(k, 100, 1, 1, device=device)).detach(), size=(IMG_SIZE, IMG_SIZE), mode='bilinear', align_corners=False)

        with torch.amp.autocast('cuda'):
            logits = D(imgs)
            loss_dataset = criterion(logits, labels)
            loss_adv = criterion(D(adv_imgs), labels[:k])
            loss_gfake = criterion(D(g_fakes), torch.zeros(k, device=device))
            d_loss = 0.85 * loss_dataset + 0.10 * loss_adv + 0.05 * loss_gfake

        scaler_D.scale(d_loss).backward()
        scaler_D.step(opt_D)
        scaler_D.update()

        with torch.no_grad():
            preds = (torch.sigmoid(logits.float()) >= 0.5).float()
            train_correct += (preds == labels).sum().item()
            train_total += labels.size(0)

        opt_G.zero_grad()
        with torch.amp.autocast('cuda'):
            gen_imgs = F.interpolate(G(torch.randn(k, 100, 1, 1, device=device)), size=(IMG_SIZE, IMG_SIZE), mode='bilinear', align_corners=False)
            g_loss = criterion(D(gen_imgs), torch.ones(k, device=device))

        scaler_G.scale(g_loss).backward()
        scaler_G.step(opt_G)
        scaler_G.update()

        running_d_loss += d_loss.item()
        running_g_loss += g_loss.item()

    scheduler_D.step()

    D.eval()
    correct, total = 0, 0
    with torch.no_grad(), torch.amp.autocast('cuda'):
        for imgs, labels in test_loader:
            imgs, labels = imgs.to(device), labels.to(device)
            preds = (torch.sigmoid(D(imgs)) >= 0.5).float()
            correct += (preds == labels).sum().item()
            total += labels.size(0)

    train_acc = (train_correct / train_total) * 100
    val_acc = (correct / total) * 100
    avg_d = running_d_loss / len(train_loader)
    avg_g = running_g_loss / len(train_loader)

    history["d_loss"].append(avg_d)
    history["g_loss"].append(avg_g)
    history["train_acc"].append(train_acc)
    history["val_acc"].append(val_acc)

    print(f"Epoch [{epoch+1}/{EPOCHS}] | D_Loss: {avg_d:.4f} | G_Loss: {avg_g:.4f} | Train Acc: {train_acc:.2f}% | Test Acc: {val_acc:.2f}%")

    if val_acc > best_acc:
        best_acc = val_acc
        torch.save(D.state_dict(), "best_discriminator.pth")

D.load_state_dict(torch.load("best_discriminator.pth", map_location=device))
D.eval()

y_true_real, y_prob_real = [], []
with torch.no_grad(), torch.amp.autocast('cuda'):
    for imgs, labels in test_loader:
        imgs = imgs.to(device)
        probs = torch.sigmoid(D(imgs).float()).cpu().numpy()
        y_prob_real.extend(probs)
        y_true_real.extend(labels.numpy())

y_true = 1 - np.array(y_true_real)
y_prob = 1 - np.array(y_prob_real)
y_pred = (y_prob >= 0.5).astype(int)

print(f"Accuracy  : {accuracy_score(y_true, y_pred)*100:.2f}%")
print(f"Precision : {precision_score(y_true, y_pred)*100:.2f}%")
print(f"Recall    : {recall_score(y_true, y_pred)*100:.2f}%")
print(f"F1-Score  : {f1_score(y_true, y_pred)*100:.2f}%")
print(f"AUC Score : {roc_auc_score(y_true, y_prob)*100:.2f}%")

cm = confusion_matrix(y_true, y_pred)
plt.figure(figsize=(6, 5))
sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", xticklabels=["Normal", "Fake"], yticklabels=["Normal", "Fake"])
plt.title("Confusion Matrix - GAN Fraud Detection")
plt.xlabel("Predicted Label")
plt.ylabel("True Label")
plt.tight_layout()
plt.savefig("confusion_matrix.png", dpi=300)