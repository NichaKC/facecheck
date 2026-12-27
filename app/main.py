import csv
import io
import math
import re
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import face
from .db import DEMO, IMG, ROOT, check_pw, db, hash_pw, init

app = FastAPI(title="FaceCheck", docs_url=None, redoc_url=None, openapi_url=None)
MAX_UPLOAD = 15 * 1024 * 1024
STATUSES = {"present", "late", "excused", "absent"}


@app.exception_handler(face.FaceError)
def face_error(_, e):
    return JSONResponse({"detail": str(e)}, 422)


def fail(msg, code=400):
    raise HTTPException(code, msg)


def now():
    return datetime.now().isoformat(timespec="seconds")


def read(up: UploadFile) -> bytes:
    data = up.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        fail("ไฟล์ใหญ่เกิน 15 MB", 413)
    return data


def save_img(data: bytes) -> str:
    name = secrets.token_urlsafe(16) + ".jpg"
    (IMG / name).write_bytes(data)
    return name


def drop_img(name):
    if name:
        (IMG / name).unlink(missing_ok=True)


# ---------- เข้าสู่ระบบ ----------
_fails: dict[str, list[float]] = {}


def throttle(key):
    recent = [t for t in _fails.get(key, []) if t > time.time() - 300]
    _fails[key] = recent
    if len(recent) >= 8:
        fail("ลองผิดหลายครั้งเกินไป รอ 5 นาทีแล้วลองใหม่", 429)


def start_login(res: Response, req: Request, role, sid=None):
    tok = secrets.token_urlsafe(32)
    with db() as c:
        c.execute("DELETE FROM tokens WHERE exp<?", (time.time(),))
        c.execute("INSERT INTO tokens VALUES(?,?,?,?)", (tok, role, sid, time.time() + 12 * 3600))
    res.set_cookie("fc_" + role, tok, httponly=True, samesite="strict", max_age=12 * 3600, secure=req.url.scheme == "https")


def who(req: Request, role):
    with db() as c:
        r = c.execute("SELECT sid FROM tokens WHERE token=? AND role=? AND exp>?",
                      (req.cookies.get("fc_" + role, ""), role, time.time())).fetchone()
    if not r:
        fail("กรุณาเข้าสู่ระบบ", 401)
    return r["sid"]


def teacher(req: Request):
    who(req, "teacher")


def student(req: Request):
    return who(req, "student")


class Login(BaseModel):
    user: str = Field("", max_length=40)
    password: str = Field(max_length=100)


@app.get("/api/info")
def info():
    with db() as c:
        return {"demo": DEMO, "demo_class": DEMO and (ROOT / "demo" / "class.jpg").is_file(), "needs_setup": not c.execute("SELECT 1 FROM config WHERE k='teacher'").fetchone()}


@app.post("/api/teacher/setup")
def setup(b: Login, req: Request, res: Response):
    if req.client.host not in ("127.0.0.1", "::1"):
        fail("ตั้งรหัสผ่านครั้งแรกได้จากเครื่องที่รันระบบเท่านั้น", 403)
    if len(b.password) < 8:
        fail("รหัสผ่านต้องยาวอย่างน้อย 8 ตัว")
    with db() as c:
        if not c.execute("INSERT OR IGNORE INTO config VALUES('teacher',?)", (hash_pw(b.password),)).rowcount:
            fail("ตั้งรหัสผ่านไว้แล้ว", 409)
    start_login(res, req, "teacher")
    return {"ok": True}


def do_login(req, res, role, user, password, stored):
    key = role + user
    throttle(key)
    if not stored or not check_pw(password, stored):
        _fails[key].append(time.time())
        fail("รหัสไม่ถูกต้อง", 401)
    _fails.pop(key, None)
    start_login(res, req, role, user or None)
    return {"ok": True}


@app.post("/api/teacher/login")
def teacher_login(b: Login, req: Request, res: Response):
    with db() as c:
        r = c.execute("SELECT v FROM config WHERE k='teacher'").fetchone()
    return do_login(req, res, "teacher", "", b.password, r and r["v"])


@app.post("/api/student/login")
def student_login(b: Login, req: Request, res: Response):
    sid = b.user.strip()
    with db() as c:
        r = c.execute("SELECT pin FROM students WHERE sid=?", (sid,)).fetchone()
    return do_login(req, res, "student", sid, b.password, r and r["pin"])


@app.post("/api/{role}/logout")
def logout(role: str, req: Request, res: Response):
    if role not in ("teacher", "student"):
        fail("ไม่พบ", 404)
    with db() as c:
        c.execute("DELETE FROM tokens WHERE token=?", (req.cookies.get("fc_" + role, ""),))
    res.delete_cookie("fc_" + role)
    return {"ok": True}


# ---------- รายชื่อและใบหน้า ----------
def all_refs(c, session=None):
    refs = {}
    for r in c.execute("SELECT sid,emb FROM faces"):
        refs.setdefault(r["sid"], []).append(np.frombuffer(r["emb"], np.float32))
    if session:  # เซลฟีที่ผ่านแล้วของคาบนี้ ช่วยให้กล้องจำลุควันนี้ได้
        for r in c.execute("SELECT sid,emb FROM attendance WHERE session=? AND method='self' AND status IN('present','late') AND emb IS NOT NULL", (session,)):
            refs.setdefault(r["sid"], []).append(np.frombuffer(r["emb"], np.float32))
    return refs


def clean_id(sid):
    sid = sid.strip()
    if not re.fullmatch(r"[0-9A-Za-z-]{3,20}", sid):
        fail(f"รหัสนักศึกษา “{sid[:30]}” ใช้ได้เฉพาะตัวเลข ตัวอักษรอังกฤษ และขีด ยาว 3-20 ตัว")
    return sid


def add_face(c, sid, data):
    emb, img = face.single(data)
    twin = None
    for other, v in all_refs(c).items():
        if other != sid and float(np.max(np.stack(v) @ emb)) >= face.AUTO:
            twin = c.execute("SELECT name FROM students WHERE sid=?", (other,)).fetchone()["name"]
    c.execute("INSERT INTO faces(sid,img,emb) VALUES(?,?,?)", (sid, save_img(img), emb.tobytes()))
    return twin


def add_student(c, sid, name, photos, pin=None):
    sid, name = clean_id(sid), name.strip()[:100]
    if not name:
        fail("กรอกชื่อด้วย")
    if c.execute("SELECT 1 FROM students WHERE sid=?", (sid,)).fetchone():
        fail(f"มีรหัส {sid} อยู่แล้ว", 409)
    pin = pin or f"{secrets.randbelow(10**6):06d}"
    c.execute("INSERT INTO students VALUES(?,?,?,?)", (sid, name, hash_pw(pin), now()))
    twins = [t for t in (add_face(c, sid, p) for p in photos) if t]
    return {"sid": sid, "name": name, "pin": pin, "similar_to": twins[0] if twins else None}


@app.get("/api/students", dependencies=[Depends(teacher)])
def students():
    with db() as c:
        imgs = {}
        for r in c.execute("SELECT id,sid,img FROM faces ORDER BY id"):
            imgs.setdefault(r["sid"], []).append(r["img"])
        return [{"sid": r["sid"], "name": r["name"], "imgs": imgs.get(r["sid"], [])}
                for r in c.execute("SELECT * FROM students ORDER BY sid")]


@app.post("/api/students", dependencies=[Depends(teacher)])
def create_student(sid: str = Form(), name: str = Form(), consent: bool = Form(False), photos: list[UploadFile] = File()):
    if not consent:
        fail("ต้องได้รับความยินยอมจากเจ้าของใบหน้าก่อน")
    data = [read(p) for p in photos[:5]]
    with db() as c:
        return add_student(c, sid, name, data)


@app.post("/api/students/bulk", dependencies=[Depends(teacher)])
def bulk(consent: bool = Form(False), photos: list[UploadFile] = File()):
    """ชื่อไฟล์: รหัส_ชื่อ นามสกุล.jpg"""
    if not consent:
        fail("ต้องได้รับความยินยอมจากเจ้าของใบหน้าก่อน")
    out = []
    for p in photos:
        fname = Path(p.filename or "").name
        sid, _, name = Path(fname).stem.partition("_")
        try:
            data = read(p)
            with db() as c:
                out.append(add_student(c, sid, name, [data]))
        except (HTTPException, face.FaceError) as e:
            out.append({"file": fname, "error": getattr(e, "detail", None) or str(e)})
    return out


def need_student(c, sid):
    r = c.execute("SELECT * FROM students WHERE sid=?", (sid,)).fetchone()
    return r or fail("ไม่พบนักศึกษา", 404)


@app.post("/api/students/{sid}/photo", dependencies=[Depends(teacher)])
def more_photo(sid: str, photo: UploadFile = File()):
    data = read(photo)
    with db() as c:
        need_student(c, sid)
        if c.execute("SELECT count(*) FROM faces WHERE sid=?", (sid,)).fetchone()[0] >= 5:
            fail("เก็บได้คนละไม่เกิน 5 รูป")
        return {"similar_to": add_face(c, sid, data)}


@app.post("/api/students/{sid}/pin", dependencies=[Depends(teacher)])
def reset_pin(sid: str):
    pin = f"{secrets.randbelow(10**6):06d}"
    with db() as c:
        need_student(c, sid)
        c.execute("UPDATE students SET pin=? WHERE sid=?", (hash_pw(pin), sid))
        c.execute("DELETE FROM tokens WHERE role='student' AND sid=?", (sid,))
    return {"pin": pin}


@app.delete("/api/students/{sid}", dependencies=[Depends(teacher)])
def delete_student(sid: str):
    with db() as c:
        need_student(c, sid)
        imgs = [r["img"] for r in c.execute("SELECT img FROM faces WHERE sid=? UNION ALL SELECT img FROM attendance WHERE sid=?", (sid, sid))]
        c.execute("DELETE FROM sightings WHERE sid=?", (sid,))
        c.execute("DELETE FROM tokens WHERE sid=?", (sid,))
        c.execute("DELETE FROM students WHERE sid=?", (sid,))
    for i in imgs:
        drop_img(i)
    return {"ok": True}


@app.get("/api/img/{name}", dependencies=[Depends(teacher)])
def image(name: str):
    if not re.fullmatch(r"[\w-]+\.jpg", name) or not (IMG / name).is_file():
        fail("ไม่พบรูป", 404)
    return FileResponse(IMG / name, headers={"Cache-Control": "private, max-age=3600"})


# ---------- คาบเรียน ----------
class NewSession(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    room: str = Field("", max_length=60)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    radius: int = Field(80, ge=20, le=2000)
    late_min: int = Field(15, ge=0, le=300)
    nrows: int = Field(5, ge=1, le=20)
    ncols: int = Field(8, ge=1, le=20)


def open_session(c):
    return c.execute("SELECT * FROM sessions WHERE closed IS NULL").fetchone()


def need_open(c, id):
    s = c.execute("SELECT * FROM sessions WHERE id=?", (id,)).fetchone() or fail("ไม่พบคาบเรียน", 404)
    if s["closed"]:
        fail("คาบนี้ปิดการเช็คชื่อแล้ว", 409)
    return s


def on_time(s):
    return "late" if datetime.now() > datetime.fromisoformat(s["opened"]) + timedelta(minutes=s["late_min"]) else "present"


@app.get("/api/sessions", dependencies=[Depends(teacher)])
def sessions():
    with db() as c:
        total = c.execute("SELECT count(*) FROM students").fetchone()[0]
        return [dict(r) | {"total": total} for r in c.execute(
            """SELECT s.*, (SELECT count(*) FROM attendance a WHERE a.session=s.id AND status='present') present,
            (SELECT count(*) FROM attendance a WHERE a.session=s.id AND status='late') late,
            (SELECT count(*) FROM attendance a WHERE a.session=s.id AND status='excused') excused
            FROM sessions s ORDER BY id DESC""")]


@app.post("/api/sessions", dependencies=[Depends(teacher)])
def create_session(b: NewSession):
    if (b.lat is None) != (b.lng is None):
        fail("กรอกพิกัดให้ครบทั้งละติจูดและลองจิจูด")
    with db() as c:
        if open_session(c):
            fail("มีคาบที่เปิดอยู่แล้ว ปิดคาบนั้นก่อน", 409)
        id = c.execute("""INSERT INTO sessions(title,room,lat,lng,radius,late_min,nrows,ncols,opened) VALUES(?,?,?,?,?,?,?,?,?)""",
                       (b.title.strip(), b.room.strip(), b.lat, b.lng, b.radius, b.late_min, b.nrows, b.ncols, now())).lastrowid
    return {"id": id}


def roster(c, id):
    return [dict(r) for r in c.execute(
        """SELECT s.sid, s.name, (SELECT img FROM faces f WHERE f.sid=s.sid ORDER BY id LIMIT 1) ref,
        CASE WHEN a.status IS NULL OR a.status='rejected' THEN 'absent' ELSE a.status END status,
        a.method,a.score,a.img,a.seat_row,a.seat_col,a.distance,a.seen,a.note,a.at
        FROM students s LEFT JOIN attendance a ON a.sid=s.sid AND a.session=? ORDER BY s.sid""", (id,))]


@app.get("/api/sessions/{id}", dependencies=[Depends(teacher)])
def session_state(id: int):
    with db() as c:
        s = c.execute("SELECT * FROM sessions WHERE id=?", (id,)).fetchone() or fail("ไม่พบคาบเรียน", 404)
        return {"session": dict(s), "roster": roster(c, id)}


@app.post("/api/sessions/{id}/close", dependencies=[Depends(teacher)])
def close_session(id: int):
    with db() as c:
        need_open(c, id)
        c.execute("UPDATE sessions SET closed=? WHERE id=?", (now(), id))
        c.execute("DELETE FROM sightings WHERE session=?", (id,))
        c.execute("UPDATE attendance SET emb=NULL WHERE session=?", (id,))
    return {"ok": True}


@app.get("/api/sessions/{id}/csv", dependencies=[Depends(teacher)])
def export(id: int):
    label = {"present": "มา", "late": "สาย", "excused": "ลา", "absent": "ขาด", "pending": "รอตรวจ"}
    how = {"camera": "กล้องหน้าห้อง", "self": "นักศึกษาเช็คเอง", "manual": "ครูเช็คให้"}
    safe = lambda v: "'" + v if v[:1] in "=+-@\t\r" and v else v
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["รหัสนักศึกษา", "ชื่อ", "สถานะ", "เวลา", "วิธีเช็ค", "แถว", "ที่นั่ง"])
    with db() as c:
        for r in roster(c, id):
            here = r["status"] != "absent"
            w.writerow([safe(r["sid"]), safe(r["name"]), label[r["status"]], (r["at"] or "") if here else "",
                        how.get(r["method"], "") if here else "", r["seat_row"] or "", r["seat_col"] or ""])
    return Response("\ufeff" + f.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="attendance-{id}.csv"'})


class Mark(BaseModel):
    sid: str
    status: str


@app.post("/api/sessions/{id}/mark", dependencies=[Depends(teacher)])
def mark(id: int, b: Mark):
    if b.status not in STATUSES | {"accept"}:
        fail("สถานะไม่ถูกต้อง")
    with db() as c:
        s = c.execute("SELECT * FROM sessions WHERE id=?", (id,)).fetchone() or fail("ไม่พบคาบเรียน", 404)
        need_student(c, b.sid)
        old = c.execute("SELECT * FROM attendance WHERE session=? AND sid=?", (id, b.sid)).fetchone()
        if b.status == "accept":  # ยืนยันรายการที่ AI ไม่มั่นใจ ใช้เวลาที่ส่งมาจริง
            if not old or old["status"] != "pending":
                fail("รายการนี้ถูกจัดการไปแล้ว", 409)
            late = datetime.fromisoformat(old["at"]) > datetime.fromisoformat(s["opened"]) + timedelta(minutes=s["late_min"])
            c.execute("UPDATE attendance SET status=?, note='ครูยืนยันแล้ว' WHERE session=? AND sid=?", ("late" if late else "present", id, b.sid))
        else:
            status = "rejected" if b.status == "absent" else b.status
            c.execute("""INSERT INTO attendance(session,sid,status,method,at) VALUES(?,?,?,'manual',?)
              ON CONFLICT(session,sid) DO UPDATE SET status=excluded.status, method='manual', at=excluded.at, note=NULL""", (id, b.sid, status, now()))
    return {"ok": True}


# ---------- สแกนทั้งห้อง ----------
def update_seen(c, s):
    """เทียบเซลฟีกับใบหน้าที่กล้องเห็น แล้วดูว่าตรงแนวที่นั่งที่แจ้งไหม"""
    sights = [dict(r) for r in c.execute("SELECT * FROM sightings WHERE session=?", (s["id"],))]
    if not sights:
        return
    for a in c.execute("SELECT * FROM attendance WHERE session=? AND method='self' AND emb IS NOT NULL", (s["id"],)).fetchall():
        emb = np.frombuffer(a["emb"], np.float32)
        best = None
        for g in sights:
            if g["sid"] and g["sid"] != a["sid"] and g["level"] == "auto":
                continue
            v = 1.0 if g["sid"] == a["sid"] and g["level"] == "auto" else float(np.frombuffer(g["emb"], np.float32) @ emb)
            at_seat = bool(a["seat_col"]) and face.near(g["cx"], a["seat_col"], s["ncols"])
            # หน้าที่มองยากนับเป็น "น่าจะใช่" ได้เฉพาะเมื่ออยู่ตรงแนวที่นั่ง
            if v >= (face.REVIEW if at_seat else face.AUTO_MARGIN) and (not best or v > best[0]):
                best = (v, "elsewhere" if not at_seat else "seat_ok" if v >= face.AUTO_MARGIN else "seat_maybe")
        seen = best[1] if best else "not_seen"
        # ภาพล่าสุดอาจหันไปอีกมุม จึงไม่ลบผลที่เคยยืนยันแล้ว
        if seen != "not_seen" or not a["seen"]:
            c.execute("UPDATE attendance SET seen=? WHERE session=? AND sid=?", (seen, s["id"], a["sid"]))


def guess_seats(faces, s):
    """เดาแถวจากความสูงในภาพ (แถวหน้าอยู่ล่าง) — เป็นค่าประมาณ"""
    ys = [f["cy"] for f in faces]
    lo, hi = min(ys), max(ys)
    for f in faces:
        f["col"] = min(s["ncols"], int(f["cx"] * s["ncols"]) + 1)
        f["row"] = 1 + round((hi - f["cy"]) / (hi - lo) * (s["nrows"] - 1)) if hi - lo > 0.12 else 1


@app.post("/api/sessions/{id}/scan", dependencies=[Depends(teacher)])
def scan(id: int, photo: UploadFile = File()):
    data = read(photo)
    faces = face.group(data)
    new, stale = [], []
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        s = need_open(c, id)
        rows = {r["sid"]: dict(r) for r in c.execute("SELECT * FROM attendance WHERE session=?", (id,))}
        claims = {k: r["seat_col"] for k, r in rows.items() if r["method"] == "self" and r["seat_col"]}
        face.match(faces, all_refs(c, id), claims, s["ncols"])
        if faces:
            guess_seats(faces, s)
            c.execute("DELETE FROM sightings WHERE session=?", (id,))
        for f in faces:
            c.execute("INSERT INTO sightings(session,cx,cy,sid,level,emb) VALUES(?,?,?,?,?,?)",
                      (id, f["cx"], f["cy"], f["sid"], f["level"], f["emb"].tobytes()))
            old = rows.get(f["sid"])
            if not f["sid"] or old and old["status"] != "pending":
                continue  # เช็คแล้ว หรือครูตัดสินแล้ว ไม่เขียนทับ
            if old and f["level"] == "review":
                continue
            status = on_time(s) if f["level"] == "auto" else "pending"
            if old:
                stale.append(old["img"])
            seat = (old["seat_row"], old["seat_col"]) if old and old["seat_col"] else (f["row"], f["col"])
            c.execute("""INSERT OR REPLACE INTO attendance(session,sid,status,method,score,img,seat_row,seat_col,at) VALUES(?,?,?,'camera',?,?,?,?,?)""",
                      (id, f["sid"], status, f["score"], save_img(f["crop"]), *seat, now()))
            if status != "pending":
                new.append(f["sid"])
        update_seen(c, s)
        names = {r["sid"]: r["name"] for r in c.execute("SELECT sid,name FROM students")}
    for i in stale:
        drop_img(i)
    keys = ("x", "y", "w", "h", "sid", "level")
    return {"faces": [{k: f[k] for k in keys} | {"score": round(f["score"], 2), "name": names.get(f["sid"])} for f in faces], "new": new}


# ---------- ฝั่งนักศึกษา ----------
def metres(a, b, c, d):
    p, q = math.radians(a), math.radians(c)
    h = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


@app.get("/api/student/me")
def me(sid: str = Depends(student)):
    with db() as c:
        st = need_student(c, sid)
        s = open_session(c)
        cur = None
        if s:
            a = c.execute("SELECT status,method,at,seat_row,seat_col,seen FROM attendance WHERE session=? AND sid=?", (s["id"], sid)).fetchone()
            taken = [[r["seat_row"], r["seat_col"]] for r in c.execute(
                "SELECT seat_row,seat_col FROM attendance WHERE session=? AND sid<>? AND method='self' AND status IN('present','late') AND seat_row IS NOT NULL", (s["id"], sid))]
            cur = {k: s[k] for k in ("id", "title", "room", "nrows", "ncols", "opened", "late_min", "radius")}
            cur |= {"needs_location": s["lat"] is not None, "mine": dict(a) if a else None, "taken": taken}
            if DEMO and s["lat"] is not None:
                cur["demo_loc"] = [s["lat"], s["lng"]]
        hist = [dict(r) for r in c.execute(
            """SELECT s.title,s.opened, CASE WHEN a.status IS NULL OR a.status='rejected' THEN 'absent' ELSE a.status END status
            FROM sessions s LEFT JOIN attendance a ON a.session=s.id AND a.sid=? WHERE s.closed IS NOT NULL AND s.opened>=? ORDER BY s.id DESC LIMIT 30""",
            (sid, st["created"]))]
    return {"sid": sid, "name": st["name"], "session": cur, "history": hist}


@app.post("/api/student/checkin")
def checkin(sid: str = Depends(student), photo: UploadFile = File(), session: int = Form(), seat_row: int = Form(), seat_col: int = Form(),
            lat: float | None = Form(None), lng: float | None = Form(None), accuracy: float = Form(0), to_teacher: bool = Form(False)):
    data = read(photo)
    emb, img = face.single(data)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        s = need_open(c, session)
        old = c.execute("SELECT * FROM attendance WHERE session=? AND sid=?", (session, sid)).fetchone()
        if old and old["status"] in ("present", "late", "excused"):
            fail("เช็คชื่อคาบนี้เรียบร้อยแล้ว", 409)
        if not (1 <= seat_row <= s["nrows"] and 1 <= seat_col <= s["ncols"]):
            fail("เลือกที่นั่งก่อน")
        problems, dist = [], None
        if s["lat"] is not None:
            if lat is None or lng is None or not (math.isfinite(lat) and math.isfinite(lng) and math.isfinite(accuracy)):
                problems.append("ไม่ได้ส่งพิกัดมา")
            else:
                dist = round(metres(s["lat"], s["lng"], lat, lng))
                if dist > s["radius"] + min(max(accuracy, 0), 50):
                    problems.append(f"อยู่ห่างห้องเรียน {dist:,} เมตร (กำหนดไว้ {s['radius']:,} เมตร)")
                elif accuracy > 200:
                    problems.append(f"สัญญาณ GPS คลาดเคลื่อนมาก (±{accuracy:,.0f} เมตร)")
        refs = all_refs(c)
        level, score = face.verify(emb, sid, refs) if sid in refs else ("no", 0.0)
        if level == "no":
            problems.append("ใบหน้าไม่ตรงกับรูปที่ลงทะเบียนไว้")
        if problems and not to_teacher:
            return {"result": "failed", "problems": problems}
        status = on_time(s) if level == "auto" and not problems else "pending"
        note = " / ".join(problems) or ("AI ไม่มั่นใจว่าเป็นคนเดียวกัน" if status == "pending" else None)
        c.execute("""INSERT OR REPLACE INTO attendance(session,sid,status,method,score,img,emb,seat_row,seat_col,distance,note,at)
            VALUES(?,?,?,'self',?,?,?,?,?,?,?,?)""", (session, sid, status, score, save_img(img), emb.tobytes(), seat_row, seat_col, dist, note, now()))
        update_seen(c, s)
    if old:
        drop_img(old["img"])
    return {"result": status}


# ---------- ข้อมูลตัวอย่าง ----------
if DEMO:
    @app.get("/api/demo/class.jpg", dependencies=[Depends(teacher)])
    def demo_class():
        return FileResponse(ROOT / "demo" / "class.jpg")

    @app.get("/api/demo/selfie")
    def demo_selfie(who: str = "me", sid: str = Depends(student)):
        files = sorted((ROOT / "demo" / "selfies").glob("*.jpg"))
        own = [f for f in files if f.stem == sid]
        pick = own if who == "me" else [f for f in files if f.stem != sid]
        return FileResponse(pick[0]) if pick else fail("นักศึกษาคนนี้ไม่มีรูปตัวอย่าง ใช้กล้องหรือแนบรูปแทน", 404)


DEMO_NAMES = ["กฤตภาส ตั้งใจเรียน", "ธนกร ใจดี", "พิมพ์ชนก แสงทอง", "ณัฐธิดา ศรีสุข", "วีรภัทร มั่นคง", "ชนิดาภา วงศ์งาม",
              "อรปรียา ยิ้มแย้ม", "สุภาพร บุญมา", "มนัสนันท์ รุ่งเรือง", "ปวริศ ทองดี", "ศุภกิจ พัฒนา"]


def seed():
    """รูปตัวอย่างไม่ได้มากับ repo: ใส่ demo/faces/01.jpg ถึง 12.jpg เองแล้วเปิดใหม่ (ดู README)"""
    with db() as c:
        c.execute("INSERT OR IGNORE INTO config VALUES('teacher',?)", (hash_pw("demo1234"),))
    files = [ROOT / "demo" / "faces" / f"{i:02d}.jpg" for i in range(1, len(DEMO_NAMES) + 1)]
    if not all(f.is_file() for f in files):
        return
    with db() as c:
        if c.execute("SELECT 1 FROM config WHERE k='seeded'").fetchone():
            return
        if c.execute("SELECT 1 FROM students").fetchone():
            return  # มีรายชื่อที่ผู้ใช้เพิ่มเองแล้ว
        for i, name in enumerate(DEMO_NAMES, 1):
            add_student(c, f"660100{i:02d}", name, [(ROOT / "demo" / "faces" / f"{i:02d}.jpg").read_bytes()], "1234")
        c.execute("INSERT INTO config VALUES('seeded','1')")


init()
if DEMO:
    try:
        seed()
    except face.FaceError as e:
        print("demo/faces:", e)


@app.middleware("http")
async def headers(req: Request, call_next):
    r = await call_next(req)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    if not req.url.path.startswith("/api/img"):
        r.headers["Cache-Control"] = "no-cache"
    return r


for path, page in {"/": "index", "/teacher": "teacher", "/student": "student"}.items():
    app.add_api_route(path, lambda page=page: FileResponse(ROOT / "static" / f"{page}.html"), include_in_schema=False)
app.mount("/static", StaticFiles(directory=ROOT / "static"))
