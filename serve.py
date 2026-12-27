"""python serve.py          ใช้บนเครื่องนี้  http://localhost:8000
python serve.py --phone  เปิดให้มือถือใน Wi-Fi เดียวกัน ผ่าน https (กล้องและ GPS บนมือถือต้องใช้ https)
เพิ่ม --real เพื่อเริ่มฐานข้อมูลเปล่าสำหรับใช้จริง"""
import datetime
import ipaddress
import os
import socket
import sys
from pathlib import Path

if "--real" in sys.argv:
    os.environ["FACECHECK_MODE"] = "real"
import uvicorn  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))  # UDP: ไม่ได้ส่งข้อมูลจริง
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def make_cert(ip):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    d = ROOT / "data" / "cert"
    d.mkdir(parents=True, exist_ok=True)
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "facecheck")])
    t = datetime.datetime.now(datetime.timezone.utc)
    alt = x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address(ip))])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(t - datetime.timedelta(days=1)).not_valid_after(t + datetime.timedelta(days=90)).add_extension(alt, False).sign(key, hashes.SHA256()))
    (d / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (d / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(d / "cert.pem"), str(d / "key.pem")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--phone" in sys.argv:
        ip = lan_ip()
        cert, key = make_cert(ip)
        print(f"\n  PC:    https://localhost:8443\n  Phone: https://{ip}:8443\n", flush=True)
        uvicorn.run("app.main:app", host="0.0.0.0", port=8443, ssl_certfile=cert, ssl_keyfile=key, log_level="warning")
    else:
        print("\n  http://localhost:8000\n", flush=True)
        uvicorn.run("app.main:app", host="127.0.0.1", port=8000, log_level="warning")
