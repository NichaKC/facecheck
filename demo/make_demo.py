"""สร้างภาพห้องเรียนและเซลฟีจำลองจากหน้าใน demo/faces (หน้าที่ AI สร้าง ไม่ใช่คนจริง)"""
import sys
from pathlib import Path
import cv2
import numpy as np
D = Path(__file__).resolve().parent
sys.path.insert(0, str(D.parent))
from app import face
rng = np.random.default_rng(7)


def main_face(im):
    return max(face.detect(im, (640, 320)), key=lambda r: r[2] * r[3])


def tone(im, gain, warm=0, noise=4):
    o = im.astype(np.float32) * gain
    o[..., 2] += warm
    o[..., 0] -= warm
    return np.clip(o + rng.normal(0, noise, im.shape), 0, 255).astype(np.uint8)


def person(cv, im, x, y, fw, shirt, ang=0, gain=1.0, blur=0):
    f = main_face(im)
    s = fw / f[2]
    c = (float(f[0] + f[2] / 2), float(f[1] + f[3] / 2))
    M = cv2.getRotationMatrix2D(c, ang, s)
    M[:, 2] += np.array([x, y]) - c
    H, W = cv.shape[:2]
    fh = f[3] * s
    cv2.ellipse(cv, (int(x), int(y + fh * 1.75)), (int(fw * 1.25), int(fh * 1.0)), 0, 180, 360, shirt, -1, cv2.LINE_AA)
    cv2.rectangle(cv, (int(x - fw * 1.25), int(y + fh * 1.75)), (int(x + fw * 1.25), int(y + fh * 2.4)), shirt, -1)
    small = cv2.warpAffine(cv2.GaussianBlur(im, (0, 0), max(0.1, 0.45 / s)), M, (W, H), flags=cv2.INTER_LINEAR)
    small = tone(small, gain)
    if blur:
        small = cv2.GaussianBlur(small, (0, 0), blur)
    m = np.zeros((H, W), np.float32)
    cv2.ellipse(m, (int(x), int(y - fh * 0.08)), (int(fw * 0.74), int(fh * 0.74)), 0, 0, 360, 1, -1)
    valid = cv2.warpAffine(np.ones(im.shape[:2], np.float32), M, (W, H))
    m = cv2.GaussianBlur(m * (valid > .99), (0, 0), fw * 0.035)[..., None]
    cv[:] = (cv * (1 - m) + small * m).astype(np.uint8)


if not all((D / "faces" / f"{i:02d}.jpg").is_file() for i in range(1, 13)):
    sys.exit("Add demo/faces/01.jpg to 12.jpg first (see README.md)")
faces = [cv2.imread(str(D / "faces" / f"{i:02d}.jpg")) for i in range(1, 13)]
W, H = 1920, 1080
cv = np.zeros((H, W, 3), np.uint8)
cv[:] = (206, 219, 222)
cv[620:] = (120, 146, 160)
for x in range(90, W, 460):
    cv2.rectangle(cv, (x, 40), (x + 330, 210), (240, 226, 205), -1)
    cv2.rectangle(cv, (x, 40), (x + 330, 210), (150, 165, 170), 8)
    cv2.line(cv, (x + 165, 40), (x + 165, 210), (150, 165, 170), 6)
white, blue, navy = (238, 238, 236), (196, 160, 120), (92, 62, 44)
# (เลขหน้า, x, y, กว้างใบหน้า, เสื้อ, เอียง, แสง, เบลอ) — 05 และ 11 ขาดเรียน, 12 ไม่มีในรายชื่อ, 10 จงใจให้มองยาก
ROWS = [
    [(4, 240, 330, 78, white, 5, .85, 0), (12, 720, 325, 76, blue, -4, .9, 0), (10, 1200, 335, 40, white, 14, .5, 2.6), (8, 1680, 330, 78, navy, -6, .85, 0)],
    [(2, 240, 545, 102, navy, -7, .95, 0), (6, 720, 540, 104, white, 4, .9, 0), (9, 1200, 548, 102, white, 8, 1.0, 0)],
    [(1, 240, 800, 138, white, 6, .95, 0), (3, 720, 805, 136, white, -5, 1.0, 0), (7, 1680, 800, 138, white, 5, .9, 0)]]
for ys, ppl in zip((520, 775, 1040), ROWS):
    for i, *a in ppl:
        person(cv, faces[i - 1], *a)
    cv2.rectangle(cv, (0, ys), (W, ys + 26), (92, 134, 176), -1)
    cv2.rectangle(cv, (0, ys + 26), (W, ys + 36), (62, 98, 134), -1)
cv2.imwrite(str(D / "class.jpg"), cv, [cv2.IMWRITE_JPEG_QUALITY, 90])

(D / "selfies").mkdir(exist_ok=True)
for i in range(1, 12):
    im = faces[i - 1]
    ang, gain, warm = rng.uniform(-9, 9), rng.uniform(.65, 1.2), rng.uniform(-12, 16)
    M = cv2.getRotationMatrix2D((512, 560), ang, 1.12)
    o = cv2.warpAffine(im, M, (1024, 1024), borderMode=cv2.BORDER_REFLECT)
    o = cv2.resize(tone(cv2.flip(o, 1), gain, warm, 7), (640, 640), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(D / "selfies" / f"660100{i:02d}.jpg"), o, [cv2.IMWRITE_JPEG_QUALITY, 82])
