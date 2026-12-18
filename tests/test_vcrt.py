from app import ai


def test_vcrt_versiuni(monkeypatch):
    monkeypatch.setattr(ai, "IS_WINDOWS", True)
    for v, ok in [("14.32.31332.0", False), ("14.44.35211.0", True), ("14.40.0.0", True), ("", False)]:
        monkeypatch.setattr(ai, "_ps", lambda *a, v=v, **k: v)
        assert ai.vcrt_ok(force=True) is ok, v


def test_vcrt_instalare_cod(monkeypatch):
    monkeypatch.setattr(ai, "IS_WINDOWS", True)
    calls = []
    def fake(script, env=None, timeout=0):
        calls.append(script)
        return 0 if "Start-Process" in script else "14.44.35211.0"
    monkeypatch.setattr(ai, "_ps", fake)
    assert ai.install_vcrt() == "14.44.35211.0"
    assert "Get-AuthenticodeSignature" in calls[0] and "Microsoft Corporation" in calls[0]
    monkeypatch.setattr(ai, "_ps", lambda script, env=None, timeout=0: 1603 if "Start-Process" in script else "14.32.1.0")
    import pytest
    with pytest.raises(RuntimeError, match="1603"):
        ai.install_vcrt()
