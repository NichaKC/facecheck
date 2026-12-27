"""ตรวจหาใบหน้า (YuNet) และแปลงใบหน้าเป็นเวกเตอร์ (SFace) — ทำงานในเครื่องนี้ทั้งหมด"""
import threading
from pathlib import Path

import cv2
import numpy as np

MODELS = Path(__file__).resolve().parent.parent / "models"

# เกณฑ์ความเหมือน (cosine) ปรับได้ตรงนี้ — ลองวัดผลด้วย tests/evaluate.py
AUTO = 0.50          # มั่นใจ เช็คให้เลย
AUTO_MARGIN = 0.42   # เช็คให้ถ้านำคนอันดับสองห่างพอ
MARGIN = 0.10
REVIEW = 0.34        # ต่ำกว่านี้ถือว่าไม่ใช่
SEAT_BONUS = 0.04    # ช่วยเล็กน้อยเมื่ออยู่ตรงแนวที่นั่งที่นักศึกษาแจ้งไว้

_lock = threading.Lock()
_det = cv2.FaceDetectorYN.create(str(MODELS / "face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.7, 0.3, 500)
_rec = cv2.FaceRecognizerSF.create(str(MODELS / "face_recognition_sface_2021dec.onnx"), "")


class FaceError(Exception):
    pass


def decode(data: bytes):
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if img is None:
        raise FaceError("เปิดไฟล์นี้เป็นรูปไม่ได้ ใช้ไฟล์ JPG หรือ PNG")
    m = max(img.shape[:2])
    if m > 2560:
        img = cv2.resize(img, None, fx=2560 / m, fy=2560 / m, interpolation=cv2.INTER_AREA)
    return img


def encode(img, quality=88):
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def _detect_at(img, size):
    h, w = img.shape[:2]
    s = size / max(h, w)
    im = cv2.resize(img, (max(1, round(w * s)), max(1, round(h * s))))
    _det.setInputSize((im.shape[1], im.shape[0]))
    r = _det.detect(im)[1]
    if r is None:
        return []
    r = r.copy()
    r[:, :14] /= s
    return list(r)


def _iou(a, b):
    x = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    y = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return x * y / (a[2] * a[3] + b[2] * b[3] - x * y + 1e-6)


def detect(img, sizes):
    """ตรวจหลายขนาด เพื่อให้เจอทั้งหน้าใหญ่ใกล้กล้องและหน้าเล็กหลังห้อง"""
    found = []
    for r in sorted((r for s in sizes for r in _detect_at(img, s)), key=lambda r: -r[14]):
        if all(_iou(r, f) < 0.35 for f in found):
            found.append(r)
    return found


def embed(img, row):
    a = _rec.alignCrop(img, row)
    v = (_rec.feature(a) + _rec.feature(cv2.flip(a, 1))).flatten()
    return (v / np.linalg.norm(v)).astype(np.float32)


def crop(img, row, pad=0.45):
    x, y, w, h = row[:4]
    H, W = img.shape[:2]
    c = img[max(0, int(y - h * pad)):min(H, int(y + h * (1 + pad))), max(0, int(x - w * pad)):min(W, int(x + w * (1 + pad)))]
    m = max(c.shape[:2])
    return cv2.resize(c, None, fx=360 / m, fy=360 / m, interpolation=cv2.INTER_AREA) if m > 360 else c


def single(data: bytes):
    """รูปหน้าตรงคนเดียว (ลงทะเบียน / เซลฟี) -> (เวกเตอร์, รูปครอปใบหน้า)"""
    img = decode(data)
    with _lock:
        faces = detect(img, (640, 320))
        if not faces:
            raise FaceError("ไม่เจอใบหน้าในรูป ลองให้หน้าอยู่กลางภาพและมีแสงพอ")
        faces.sort(key=lambda r: -r[2] * r[3])
        f = faces[0]
        if len(faces) > 1 and faces[1][2] * faces[1][3] > 0.5 * f[2] * f[3]:
            raise FaceError("ในรูปมีหลายใบหน้า ถ่ายให้มีคุณคนเดียว")
        if f[2] < 70:
            raise FaceError("ใบหน้าเล็กเกินไป ขยับเข้าใกล้กล้องอีกนิด")
        eyes, mid = abs(f[4] - f[6]), (f[4] + f[6]) / 2
        if eyes < 0.22 * f[2] or abs(f[8] - mid) > 0.45 * eyes:
            raise FaceError("หันหน้าตรงเข้าหากล้องแล้วถ่ายใหม่")
        return embed(img, f), encode(crop(img, f))


def group(data: bytes):
    """ภาพทั้งห้อง -> รายการใบหน้า พิกัดเป็นสัดส่วน 0-1 ของภาพ"""
    img = decode(data)
    H, W = img.shape[:2]
    out = []
    with _lock:
        for r in detect(img, (1920, 960, 480)):
            if r[2] < 18:
                continue
            x, y, w, h = (float(v) for v in r[:4])
            out.append(dict(x=x / W, y=y / H, w=w / W, h=h / H, cx=(x + w / 2) / W, cy=(y + h / 2) / H,
                            emb=embed(img, r), crop=encode(crop(img, r))))
    return out


def match(faces, refs, claims=None, cols=1):
    """จับคู่หนึ่งใบหน้าต่อหนึ่งคน
    refs: {sid: [เวกเตอร์,...]}  claims: {sid: คอลัมน์ที่นั่งที่แจ้งไว้ เริ่มที่ 1}
    เติม f['sid'], f['score'], f['level'] = auto | review | unknown"""
    claims, sids = claims or {}, list(refs)
    for f in faces:
        f.update(sid=None, score=0.0, level="unknown")
    if not faces or not sids:
        return faces
    S = np.array([[float(np.max(np.stack(refs[s]) @ f["emb"])) for s in sids] for f in faces])
    E = S.copy()
    for j, s in enumerate(sids):
        if claims.get(s):
            for i, f in enumerate(faces):
                if near(f["cx"], claims[s], cols):
                    E[i, j] += SEAT_BONUS
    used_f, used_s = set(), set()
    for k in np.argsort(-E, axis=None):
        i, j = divmod(int(k), len(sids))
        if E[i, j] < REVIEW:
            break
        if i in used_f or j in used_s:
            continue
        used_f.add(i)
        used_s.add(j)
        second = np.delete(E[i], j).max() if len(sids) > 1 else 0
        sure = E[i, j] >= AUTO_MARGIN and E[i, j] - second >= MARGIN or E[i, j] >= AUTO and E[i, j] - second >= MARGIN / 2
        faces[i].update(sid=sids[j], score=float(S[i, j]), level="auto" if sure else "review")
    for i, f in enumerate(faces):
        if not f["sid"]:
            f["score"] = float(S[i].max())
    return faces


def near(cx, col, cols):
    """ใบหน้าอยู่ตรงแนวคอลัมน์ที่แจ้งไหม (ยอมคลาดเคลื่อนหนึ่งที่นั่ง)"""
    return abs(cx * cols - (col - 0.5)) <= 1.25


def verify(emb, sid, refs):
    """หน้าในเซลฟีเป็นเจ้าของรหัสจริงไหม -> (ระดับ, คะแนน)"""
    own = float(np.max(np.stack(refs[sid]) @ emb))
    other = max((float(np.max(np.stack(v) @ emb)) for s, v in refs.items() if s != sid), default=0.0)
    if own >= AUTO and own - other >= MARGIN / 2:
        return "auto", own
    return ("review" if own >= REVIEW and own > other else "no"), own
