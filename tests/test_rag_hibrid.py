"""Etapa 1 documente: articole, căutare hibridă, versiuni vechi, indexare automată."""
import json
import os
import time

import numpy as np
import pytest

from app import airag


def test_articole_detectate_si_purtate():
    pieces = [(1, "Capitolul I\nArt. 1. - (1) Prezentul ordin reglementează...\nArt. 2. - Definiții..."),
              (2, "continuare definiții care țin tot de articolul doi, fără titlu nou, text suficient de lung aici"),
              (3, "ARTICOLUL 32\n(1) Documentația cadastrală conține... conform art. 5 din lege"),
              (4, "Art. 32^1. - Dispoziții speciale")]
    out = airag._with_articles(pieces)
    assert out[0][2] == "art. 1–2"
    assert out[1][2] == "art. 2"
    assert out[2][2] == "art. 32"          # „art. 5” din text e o trimitere, nu un titlu
    assert out[3][2] == "art. 32^1"
    assert airag._art_range("art. 32–34") == (32, 34)


def test_tokeni_fara_diacritice():
    assert airag._tokens("Documentația cadastrală, HG 1112") == ["documen", "cadastr", "1112"]
    assert airag._tokens("documentatia CADASTRALE") == ["documen", "cadastr"]


@pytest.fixture
def col(tmp_path, monkeypatch):
    monkeypatch.setattr(airag, "RAG_DIR", tmp_path)
    vocab = {}

    def emb(model, texts):   # „embedding” simplu, determinist: sac de cuvinte
        out = []
        for t in texts:
            v = np.zeros(256, dtype=np.float32)
            for w in airag._tokens(t):
                v[vocab.setdefault(w, len(vocab) % 256)] += 1
            out.append(v.tolist())
        return out
    monkeypatch.setattr(airag, "_embed", emb)
    cid = "c1c1c1c1"
    d = tmp_path / cid
    d.mkdir()
    chunks = [{"f": "/d/ordin600.pdf", "p": 10, "t": "Recepția lucrărilor de specialitate se face de oficiul teritorial.", "a": "art. 12"},
              {"f": "/d/ordin600.pdf", "p": 28, "t": "Documentația cadastrală pentru înscrierea construcției conține planul de amplasament.", "a": "art. 32"},
              {"f": "/d/ordin600.pdf", "p": 29, "t": "Se anexează releveul și certificatul de atestare fiscală.", "a": "art. 32"},
              {"f": "/d/hg1112.pdf", "p": 1, "t": "HG 1112 privind tarifele pentru serviciile ANCPI.", "a": "art. 1"},
              {"f": "/d/ordin600_vechi.pdf", "p": 28, "t": "Documentația cadastrală pentru înscrierea construcției, varianta veche.", "a": "art. 32"}]
    with open(d / "chunks.jsonl", "w", encoding="utf-8") as fh:
        for c in chunks:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    np.save(d / "vectors.npy", np.array([emb("", [c["t"]])[0] for c in chunks], dtype=np.float32))
    (d / "meta.json").write_text(json.dumps({"id": cid, "name": "t", "folders": [str(tmp_path)], "model": "x", "files": {}}))
    airag._cache.clear(); airag._bm25.clear()
    return cid


def test_cuvant_exact_gasit(col):
    r = airag.search(col, "HG 1112 tarife", 2)
    assert r[0]["name"] == "hg1112.pdf"


def test_articol_cerut_urca_in_fata(col):
    r = airag.search(col, "ce prevede art. 32?", 3)
    assert r[0]["article"] == "art. 32" and r[1]["article"] == "art. 32"


def test_versiune_veche_exclusa(col, tmp_path):
    f = tmp_path / "ordin600_vechi.pdf"
    f.write_text("x")
    m = airag._meta(col)
    m["old"] = ["/d/ordin600_vechi.pdf"]
    airag._save_meta(col, m)
    names = [x["name"] for x in airag.search(col, "documentația cadastrală construcție", 5)]
    assert "ordin600_vechi.pdf" not in names
    names = [x["name"] for x in airag.search(col, "documentația cadastrală construcție", 5, include_old=True)]
    assert "ordin600_vechi.pdf" in names
    airag.set_old(col, 0, "ordin600_vechi.pdf", True)
    assert str(f) in airag._meta(col)["old"]


def test_schimbari_pentru_indexarea_automata(tmp_path, monkeypatch):
    monkeypatch.setattr(airag, "RAG_DIR", tmp_path / "rag")
    docs = tmp_path / "docs"
    docs.mkdir()
    (tmp_path / "rag" / "c2c2c2c2").mkdir(parents=True)
    a = docs / "a.pdf"
    a.write_text("x")
    old = time.time() - 600
    os.utime(a, (old, old))
    (docs / "nou.pdf").write_text("abia copiat")       # prea nou: încă se poate copia
    m = {"id": "c2c2c2c2", "folders": [str(docs)], "files": {str(docs / "sters.pdf"): {"sig": [1, 1], "chunks": 3}}}
    (tmp_path / "rag" / "c2c2c2c2" / "meta.json").write_text(json.dumps(m))
    assert airag.pending_changes("c2c2c2c2") == 2               # a.pdf nou + sters.pdf dispărut; nou.pdf încă nu
