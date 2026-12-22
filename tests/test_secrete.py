"""S05: secretele se scriu criptate pe disc și se citesc transparent (DPAPI simulat pe Linux)."""
import json

from app import auth, config, secretbox


def _fake(monkeypatch):
    monkeypatch.setattr(secretbox, "available", lambda: True)
    monkeypatch.setattr(secretbox, "_call", lambda protect_, b, e=None: bytes(x ^ 0x5A for x in b))


def test_config_criptat_pe_disc(monkeypatch, tmp_path):
    _fake(monkeypatch)
    f = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_FILE", f)
    cfg = {"port": 1, "update": {"token": "ghp_secret"}, "alerts": {"discord": {"webhook": "https://x/y"}, "email": {"password": "p"}}}
    config.save_config(cfg)
    disk = json.loads(f.read_text())
    assert disk["update"]["token"].startswith("dpapi:") and "ghp_secret" not in f.read_text()
    assert "https://x/y" not in f.read_text() and disk["port"] == 1
    assert cfg["update"]["token"] == "ghp_secret"            # memoria rămâne în clar
    back = config.load_config()
    assert back["update"]["token"] == "ghp_secret" and back["alerts"]["email"]["password"] == "p"


def test_totp_criptat(monkeypatch, tmp_path):
    _fake(monkeypatch)
    f = tmp_path / "users.json"
    monkeypatch.setattr(auth, "USERS_FILE", f)
    auth.set_user("u", "Parola-Lunga-123", "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP")
    assert "JBSWY3DP" not in f.read_text()
    assert auth.get_users()["u"]["totp"] == "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


def test_valori_vechi_in_clar_merg():
    assert secretbox.reveal("text simplu") == "text simplu"
    assert secretbox.config_from_disk({"update": {"token": "abc"}})["update"]["token"] == "abc"
