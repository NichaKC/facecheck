"""ทดสอบทั้งระบบกับฐานข้อมูลชั่วคราว: pip install httpx แล้ว python tests/test_flow.py"""
import os
import sys
import tempfile
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R))
if not (R / "demo/class.jpg").is_file():
    sys.exit("Demo images are missing (see README.md)")
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["FACECHECK_DATA"] = tmp.name
from fastapi.testclient import TestClient
from app.main import app
T, HERE = TestClient(app), dict(lat=13.7367, lng=100.5231)
pic = lambda p: (R / "demo" / p).read_bytes()
ok = lambda name, cond, got="": (print("ok  " if cond else "FAIL", name, "" if cond else got), bad.append(name) if not cond else None)
bad = []
def login(i):
    c = TestClient(app); r = c.post("/api/student/login", json=dict(user=f"660100{i:02d}", password="1234")); assert r.status_code == 200, r.text; return c
def check(c, sid, img, row=1, col=1, **k):
    return c.post("/api/student/checkin", data=dict(session=sid, seat_row=row, seat_col=col, accuracy=10, **{**HERE, **k}), files=dict(photo=("a.jpg", img)))
st = lambda i: next(r for r in T.get(f"/api/sessions/{S}").json()["roster"] if r["sid"] == f"660100{i:02d}")

ok("ต้องล็อกอินก่อน", T.get("/api/students").status_code == 401)
ok("รหัสครูผิด", T.post("/api/teacher/login", json=dict(password="x")).status_code == 401)
ok("ครูเข้าได้", T.post("/api/teacher/login", json=dict(password="demo1234")).status_code == 200)
ok("รายชื่อ 11 คน", len(T.get("/api/students").json()) == 11)
S = T.post("/api/sessions", json=dict(title="ทดสอบ", nrows=3, ncols=4, **HERE)).json()["id"]
ok("เปิดซ้อนไม่ได้", T.post("/api/sessions", json=dict(title="x")).status_code == 409)
a5, a10, a11 = login(5), login(10), login(11)
ok("นักศึกษาเข้า API ครูไม่ได้", a5.get("/api/students").status_code == 401)
r = check(a5, S, pic("selfies/66010002.jpg")).json(); ok("หน้าคนอื่นถูกปฏิเสธ", r["result"] == "failed", r)
r = check(a5, S, pic("selfies/66010005.jpg"), lat=13.77).json(); ok("อยู่ไกลถูกปฏิเสธ", r["result"] == "failed" and "ห่าง" in r["problems"][0], r)
r = check(a5, S, pic("selfies/66010005.jpg"), lat="nan"); ok("พิกัดเพี้ยนไม่ผ่าน", r.json().get("result") == "failed", r.text)
ok("ไม่มีแถวตกค้าง", st(5)["status"] == "absent")
r = check(a5, S, pic("selfies/66010005.jpg"), lat=13.77, to_teacher=True).json(); ok("ส่งให้ครูตรวจ", r["result"] == "pending", r)
T.post(f"/api/sessions/{S}/mark", json=dict(sid="66010005", status="accept")); ok("ครูยืนยัน", st(5)["status"] == "present")
d = T.post(f"/api/sessions/{S}/scan", files=dict(photo=("c.jpg", pic("class.jpg")))).json()
got = sorted(int(x[-2:]) for x in d["new"]); ok("สแกนจำได้ 8 คนถูกต้อง", got == [1, 2, 3, 4, 6, 7, 8, 9], got)
ok("คนนอกและคนเบลอไม่ถูกเดา", sum(f["level"] == "unknown" for f in d["faces"]) == 2, d["faces"])
ok("สแกนไม่ทับของเดิม", st(5)["method"] == "self")
r = check(a10, S, pic("selfies/66010010.jpg"), 3, 3).json(); ok("คนที่กล้องมองไม่ชัดเช็คเองผ่าน", r["result"] == "present", r)
print("     กล้องเทียบที่นั่งคน 10:", st(10)["seen"])
r = check(a11, S, pic("selfies/66010011.jpg"), 1, 3).json(); ok("คนที่ไม่อยู่ในภาพ: กล้องไม่เห็น", st(11)["seen"] == "not_seen", st(11)["seen"])
ok("เช็คซ้ำไม่ได้", check(a10, S, pic("selfies/66010010.jpg")).status_code == 409)
T.post(f"/api/sessions/{S}/mark", json=dict(sid="66010001", status="absent"))
T.post(f"/api/sessions/{S}/scan", files=dict(photo=("c.jpg", pic("class.jpg")))); ok("กล้องไม่แก้คำตัดสินของครู", st(1)["status"] == "absent")
print("     หลังสแกนซ้ำ คน 10:", st(10)["seen"], "คน 5:", st(5)["seen"], "คน 11:", st(11)["seen"])
c = T.get(f"/api/sessions/{S}/csv"); ok("CSV", c.content.startswith(b"\xef\xbb\xbf") and len(c.text.strip().splitlines()) == 12)
ok("ไฟล์เสีย", T.post(f"/api/sessions/{S}/scan", files=dict(photo=("c.jpg", b"zz"))).status_code == 422)
ok("ต้องยินยอม", T.post("/api/students", data=dict(sid="9999", name="ก"), files=dict(photos=("a.jpg", pic("faces/12.jpg")))).status_code == 400)
r = T.post("/api/students/bulk", data=dict(consent=True), files=[("photos", ("99990001_ทดลอง หนึ่ง.jpg", pic("faces/12.jpg"))), ("photos", ("bad.jpg", b"x"))]).json()
ok("เพิ่มหลายคน", r[0].get("pin") and r[1].get("error"), r)
n = len(list(Path(tmp.name, "img").iterdir())); ok("ลบคนแล้วรูปหาย", T.delete("/api/students/99990001").status_code == 200 and len(list(Path(tmp.name, "img").iterdir())) == n - 1)
ok("ปิดคาบ", T.post(f"/api/sessions/{S}/close").status_code == 200)
ok("ปิดแล้วเช็คไม่ได้", check(a11, S, pic("selfies/66010011.jpg")).status_code == 409)
h = login(1).get("/api/student/me").json()["history"]; ok("ประวัตินักศึกษา", h and h[0]["status"] == "absent", h)
print("ไม่ผ่าน:", bad or "ไม่มี"); sys.exit(bool(bad))
