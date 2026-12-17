"""S05: planul de drepturi Windows: datele doar pentru SYSTEM și Administratori."""
from app import hardening
from app.config import BASE_DIR, DATA_DIR


def test_plan_drepturi():
    p = hardening.plan()
    data = [c for c in p if c[0] == str(DATA_DIR)]
    assert data and all("*S-1-5-32-545:(OI)(CI)RX" not in c for c in data)
    assert any("/inheritance:r" in c for c in data)
    assert any(c[0] == str(BASE_DIR) and "*S-1-5-11" in c for c in p)      # Authenticated Users scos
    assert any("/reset" in c for c in p)
