"""Model, karta modelu i alert AL-11 są spójne (US-41, US-42; zagrożenie T-19)."""

import json
from pathlib import Path

import pytest
import yaml
from feniks_ai.dataset import file_sha256
from feniks_ai.features import feature_names

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "ai" / "model"
CARD = MODEL_DIR / "model-card.json"


def _rule(name):
    doc = yaml.safe_load((ROOT / "monitoring/prometheus/rules/feniks-ai.yml").read_text())
    return next(r for g in doc["groups"] for r in g["rules"] if r.get("alert") == name)


def test_al11_uses_threshold_exported_from_model_card():
    rule = _rule("PredictedFailureRisk")
    assert "feniks_failure_risk_threshold" in rule["expr"]
    assert rule["for"] == "1m" and rule["labels"]["alert_id"] == "AL-11"


@pytest.mark.skipif(not CARD.exists(), reason="brak wytrenowanego modelu (ai/model/model-card.json)")
def test_model_matches_card():
    joblib = pytest.importorskip("joblib")
    card = json.loads(CARD.read_text())
    path = MODEL_DIR / card["integralnosc"]["plik"]
    assert file_sha256(path) == card["integralnosc"]["sha256"]
    bundle = joblib.load(path)
    assert bundle["theta"] == pytest.approx(card["theta"])
    assert bundle["version"] == card["wersja"]
    assert bundle["features"] == feature_names()
    assert 0.0 < card["theta"] < 1.0


@pytest.mark.skipif(not CARD.exists(), reason="brak wytrenowanego modelu")
def test_predictor_refuses_tampered_model(tmp_path):
    from predictor.app import load_model
    card = json.loads(CARD.read_text())
    (tmp_path / "model-card.json").write_text(CARD.read_text())
    data = (MODEL_DIR / card["integralnosc"]["plik"]).read_bytes()
    (tmp_path / card["integralnosc"]["plik"]).write_bytes(data + b"\0")
    with pytest.raises(SystemExit, match="SHA-256"):
        load_model(tmp_path)
    (tmp_path / card["integralnosc"]["plik"]).write_bytes(data)
    assert load_model(tmp_path)["theta"] == card["theta"]
