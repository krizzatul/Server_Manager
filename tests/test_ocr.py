"""S09: OCR reîncearcă erorile trecătoare, marchează fișierele parțiale și nu lasă indexul nepotrivit."""

import pytest
from PIL import Image

from app import airag


def _ocr(tmp_path, monkeypatch, reads):
    monkeypatch.setattr(airag.time, "sleep", lambda s: None)
    o = airag.Ocr("vl:1", tmp_path / "ocr", {"file": "x"})
    it = iter(reads)

    def read(_jpeg):
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(o, "_read", read)
    return o


def test_eroare_trecatoare_reincercata(tmp_path, monkeypatch):
    img = tmp_path / "a.png"
    Image.new("RGB", (50, 50), "white").save(img)
    o = _ocr(tmp_path, monkeypatch, [RuntimeError("Ollama ocupat"), "EXTRAS CF 123 text suficient de lung pentru index"])
    assert o.image(img)[0][1].startswith("EXTRAS")


def test_eroare_persistenta_se_reia_mai_tarziu(tmp_path, monkeypatch):
    img = tmp_path / "a.png"
    Image.new("RGB", (50, 50), "white").save(img)
    o = _ocr(tmp_path, monkeypatch, [RuntimeError("x")] * 3)
    with pytest.raises(airag.OcrTransient):
        o.image(img)


def test_tiff_cu_multe_pagini_e_partial(tmp_path, monkeypatch):
    monkeypatch.setattr(airag, "OCR_MAX_PAGES", 2)
    img = tmp_path / "m.tif"
    fr = [Image.new("RGB", (40, 40), c) for c in ("white", "gray", "black")]
    fr[0].save(img, save_all=True, append_images=fr[1:])
    o = _ocr(tmp_path, monkeypatch, ["pagina unu text", "pagina doi text"])
    assert len(o.image(img)) == 2 and "2 din 3" in o.partial


def test_index_nepotrivit_refuzat(tmp_path, monkeypatch):
    import json
    import numpy as np
    monkeypatch.setattr(airag, "RAG_DIR", tmp_path)
    d = tmp_path / "c0c0c0c0"
    d.mkdir()
    np.save(d / "vectors.npy", np.zeros((3, 4), dtype=np.float32))
    (d / "chunks.jsonl").write_text(json.dumps({"f": "a", "p": 1, "t": "x"}) + "\n")
    airag._cache.pop("c0c0c0c0", None)
    with pytest.raises(RuntimeError, match="incomplet"):
        airag._load("c0c0c0c0")


def test_prompt_glm_ocr():
    assert airag.ocr_prompt("glm-ocr:latest") == "Text Recognition:"
    assert airag.ocr_prompt("qwen3-vl:8b") == airag.OCR_PROMPT
