"""วัดความแม่นของภาพตัวอย่าง: python tests/evaluate.py"""
import sys
from pathlib import Path
import numpy as np
R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R))
if not (R / "demo/class.jpg").is_file():
    sys.exit("Demo images are missing (see README.md)")
from app import face
refs = {f"660100{i:02d}": [face.single((R / f"demo/faces/{i:02d}.jpg").read_bytes())[0]] for i in range(1, 12)}
print("เซลฟี: คะแนนตัวเอง / คนอื่นที่ใกล้สุด / ผล")
for s in refs:
    e = face.single((R / f"demo/selfies/{s}.jpg").read_bytes())[0]
    o = max(float(v[0] @ e) for k, v in refs.items() if k != s)
    wrong = [k for k in refs if k != s and face.verify(e, k, refs)[0] != "no"]
    print(s, "%.2f %.2f" % (float(refs[s][0] @ e), o), face.verify(e, s, refs)[0], "สวมรอยได้:", wrong)
stranger = face.single((R / "demo/faces/12.jpg").read_bytes())[0]
print("คนนอก สูงสุด %.2f" % max(float(v[0] @ stranger) for v in refs.values()))
print("ภาพห้องเรียน")
for f in sorted(face.match(face.group((R / "demo/class.jpg").read_bytes()), refs), key=lambda f: (round(f["cy"], 1), f["cx"])):
    print("x=%.2f y=%.2f" % (f["cx"], f["cy"]), f["sid"], "%.2f" % f["score"], f["level"])
