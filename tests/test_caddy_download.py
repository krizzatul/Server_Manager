import hashlib
import pytest
from app import website, winops


class _R:
    def __init__(self, data): self.data = data
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self, n=-1): return self.data


def test_amprenta_gresita_refuzata(monkeypatch, tmp_path):
    monkeypatch.setattr(website.urllib.request, "urlopen", lambda *a, **k: _R(b"altceva"))
    with pytest.raises(website.SiteError, match="amprenta"):
        website._download_caddy(tmp_path)


def test_cade_pe_powershell_la_eroare_certificat(monkeypatch, tmp_path):
    good = b"zip-bun"
    monkeypatch.setattr(website, "CADDY_SHA256", hashlib.sha256(good).hexdigest())
    def bad(*a, **k):
        raise website.urllib.error.URLError("CERTIFICATE_VERIFY_FAILED")
    monkeypatch.setattr(website.urllib.request, "urlopen", bad)
    def fake_ps(script, args=None, timeout=60):
        assert "Invoke-WebRequest" in script
        open(args["OUT"], "wb").write(good)
    monkeypatch.setattr(winops, "ps", fake_ps)
    assert website._download_caddy(tmp_path) == good
    assert not (tmp_path / "caddy-download.zip").exists()
