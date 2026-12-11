"""Configurare inițială: utilizator + 2FA, certificat HTTPS, fișier de configurare.

Rulează:  python configurare.py            (prima dată sau pentru a adăuga / reseta un utilizator)
          python configurare.py --cert     (doar regenerează certificatul)
"""
import datetime
import getpass
import ipaddress
import socket
import sys

import pyotp

from app.auth import get_users, set_user
from app.config import CONFIG, CONFIG_FILE, resolve_path, save_config


def make_cert():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    host = socket.gethostname()
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Server Manager")])
    alt = [x509.DNSName(host), x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .sign(key, hashes.SHA256()))
    resolve_path(CONFIG["cert_file"]).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    resolve_path(CONFIG["key_file"]).write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    print(f"✔ Certificat HTTPS autosemnat creat pentru {host} (valabil 10 ani).")


def make_user():
    users = get_users()
    if users:
        print("Utilizatori existenți:", ", ".join(users))
    username = input("Nume utilizator [admin]: ").strip() or "admin"
    while True:
        pw = getpass.getpass("Parolă (minim 12 caractere): ")
        if len(pw) < 12:
            print("  Prea scurtă.")
            continue
        if pw != getpass.getpass("Repetă parola: "):
            print("  Parolele nu coincid.")
            continue
        break
    secret = pyotp.random_base32()
    uri = pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=f"ServerManager-{socket.gethostname()}")
    print("\nScanează codul QR cu Google Authenticator / Microsoft Authenticator / Authy:\n")
    try:
        import qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(uri)
        qr.print_ascii(invert=True)
    except Exception:
        pass
    print(f"Sau introdu manual cheia: {secret}\n")
    while True:
        code = input("Introdu codul de 6 cifre din aplicație pentru verificare: ").strip().replace(" ", "")
        if pyotp.TOTP(secret).verify(code, valid_window=1):
            break
        print("  Cod greșit, mai încearcă.")
    set_user(username, pw, secret)
    print(f"✔ Utilizatorul '{username}' a fost salvat.")


def main():
    if not CONFIG_FILE.exists():
        save_config(CONFIG)
        print(f"✔ Configurare creată: {CONFIG_FILE}")
    if "--cert" in sys.argv:
        make_cert()
        return
    if CONFIG["tls"] and not resolve_path(CONFIG["cert_file"]).exists():
        make_cert()
    make_user()
    print("\nGata. Pornește panoul cu:  python -m app.main")


if __name__ == "__main__":
    main()
