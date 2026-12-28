"""Modelul pentru scanări: varianta care scrie direct, nu cea care raționează întâi."""
import pytest

from app import ai
from app.config import CONFIG


@pytest.mark.parametrize("salvat,asteptat", [({}, ai.OCR_MODEL), ({"ocr_model": "qwen3-vl:8b"}, ai.OCR_MODEL), ({"ocr_model": "glm-ocr"}, "glm-ocr")])
def test_modelul_implicit(monkeypatch, salvat, asteptat):
    monkeypatch.setitem(CONFIG, "ai", salvat)
    assert ai.cfg()["ocr_model"] == asteptat


def test_lista_recomandata():
    n = [x["name"] for x in ai.SUGGEST]
    assert "qwen3-vl:8b-instruct" in n and "qwen3-vl:8b" not in n and all(ai.check_name(x) for x in n)
