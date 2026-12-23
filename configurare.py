"""Configurare inițială: utilizator + 2FA, certificat HTTPS, fișier de configurare.

Rulează:  python configurare.py            (prima dată sau pentru a adăuga / reseta un utilizator)
          python configurare.py --cert     (doar regenerează certificatul)
          python configurare.py --la-instalare        (din instalare.ps1: nu cere cont nou dacă există deja unul folosibil)
          python configurare.py --din-copie FIȘIER    (Windows reinstalat: conturile și setările dintr-o copie .smsafe)
          python configurare.py --port N              (schimbă portul, 0 = îl păstrează; scrie portul folosit)
"""
import datetime
import getpass
import ipaddress
import os
import socket
import sys

import pyotp

from app.auth import get_users, set_user
from app.config import CONFIG, CONFIG_FILE, USERS_FILE, read_json, resolve_path, save_config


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


def from_backup(path: str) -> int:
    """Întrebăm parola până e bună: pe un Windows nou, fără ea nu se poate face nimic."""
    from pathlib import Path
    from app import safecopy
    env = os.environ.pop("SM_PAROLA_COPIEI", "")
    print(f"Copia: {path}")
    while True:
        pw = env or getpass.getpass("Parola copiilor panoului: ")
        try:
            man = safecopy.restore_file(Path(path), pw)
            break
        except safecopy.SafeError as e:
            print(f"  {e}")
            if env or "Parolă greșită" not in str(e):
                return 1
    print(f"✔ Readuse din copia din {man['created'].replace('T', ' ')}: conturile ({', '.join(man['accounts'])}), setările"
          + (" și site-ul firmei" if man.get("site") else "") + ".")
    print("  Te conectezi cu parola și codul 2FA de dinainte.")
    return 0


def set_port(port: int) -> int:
    """Cu adresa publică activă, panoul ascultă pe un port intern, iar cel public e al serverului web: nu îl schimbăm de aici."""
    if port and not CONFIG.get("public", {}).get("active"):
        if not 1 <= port <= 65535:
            raise SystemExit("Port invalid.")
        CONFIG["port"] = port
        save_config(CONFIG)
    return int(CONFIG["port"])


def usable_users() -> bool:
    users = get_users()
    if not users:
        return False
    if any(u.get("totp") for u in users.values()):
        print(f"✔ Conturile existente au fost păstrate: {', '.join(users)}")
        return True
    print("Conturile găsite sunt criptate cu cheia altui Windows, deci codurile lor 2FA nu mai pot fi citite.")
    print("Dacă ai o copie a panoului, oprește aici (Ctrl+C) și rulează REINSTALARE.cmd din dosarul copiilor.")
    print("Altfel, scrie mai jos același nume de utilizator, cu o parolă nouă.")
    return False


def main():
    if "--port" in sys.argv:
        print(set_port(int(sys.argv[sys.argv.index("--port") + 1])))
        return
    if "--adresa" in sys.argv:                           # adresa publică, dacă e activă
        pub = CONFIG.get("public", {})
        print(f"https://{pub['domain']}:{pub['port']}" if pub.get("active") and pub.get("domain") else "")
        return
    if not CONFIG_FILE.exists():
        save_config(CONFIG)
        print(f"✔ Configurare creată: {CONFIG_FILE}")
    if "--cert" in sys.argv:
        make_cert()
        return
    if CONFIG["tls"] and not resolve_path(CONFIG["cert_file"]).exists():
        make_cert()
    if "--din-copie" in sys.argv:
        if read_json(USERS_FILE, {}) and usable_users():
            print("Panoul are deja conturi folosibile; copia se restaurează din Backup → Panou și aplicații.")
            return
        sys.exit(from_backup(sys.argv[sys.argv.index("--din-copie") + 1]))
    if "--la-instalare" in sys.argv and usable_users():
        return
    make_user()
    print("\nGata. Pornește panoul cu:  python -m app.main")


if __name__ == "__main__":
    main()
