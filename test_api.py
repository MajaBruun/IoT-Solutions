# =============================================================================
# tests/test_api.py – Automatiserede tests (pytest)
#
# Kør med: pytest tests/ -v
#
# TestClient fra FastAPI simulerer HTTP-requests uden at starte en server.
# Tests bruger en in-memory SQLite-database (adskilt fra prod-databasen).
#
# To testklasser:
#   TestLogic  – unit tests af domænelogikken i logic.py
#   TestAPI    – integrationstests af API-endpoints i main.py
# =============================================================================

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import get_db
from app.models import Base
from app.logic import evaluate_sensor_value

# ── Testdatabase (SQLite in-memory) ───────────────────────────────────────────
# Isolerer tests fra produktionsdatabasen

engine = create_engine("sqlite:///./test.db", connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

# Erstat produktions-DB med test-DB i alle endpoints
app.dependency_overrides[get_db] = override_get_db

client  = TestClient(app)
HEADERS = {"x-api-key": "iot-demo-key-2024"}  # korrekt API-nøgle


# ── Del 1: Unit tests af domænelogik ──────────────────────────────────────────

class TestLogic:
    """Tester threshold-check i logic.py direkte – uden HTTP."""

    def test_normal_temperatur_er_ok(self):
        result = evaluate_sensor_value("temperature", 45.0)
        assert result["anomaly"] is False

    def test_for_hoej_temperatur_er_anomali(self):
        result = evaluate_sensor_value("temperature", 99.0)
        assert result["anomaly"] is True
        assert result["severity"] == "CRITICAL"

    def test_normal_vibration_er_ok(self):
        result = evaluate_sensor_value("vibration", 2.0)
        assert result["anomaly"] is False

    def test_for_hoej_vibration_er_anomali(self):
        result = evaluate_sensor_value("vibration", 8.0)
        assert result["anomaly"] is True

    def test_ukendt_sensortype_bruger_default(self):
        # Ukendt type → default range 0–100, 50 er OK
        result = evaluate_sensor_value("ukendt_sensor", 50.0)
        assert result["anomaly"] is False


# ── Del 2: Integrationstests af API-endpoints ─────────────────────────────────

class TestAPI:
    """Sender rigtige HTTP-requests til API'et og tjekker responses."""

    def test_health_endpoint_returnerer_ok(self):
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_manglende_api_noegle_giver_fejl(self):
        # Request uden x-api-key header → 422 Unprocessable Entity
        r = client.post("/sensors/reading", json={
            "device_id": "dev-1", "sensor_type": "temperature", "value": 50.0
        })
        assert r.status_code == 422

    def test_normal_maaling_opretter_ingen_alarm(self):
        r = client.post("/sensors/reading", headers=HEADERS, json={
            "device_id": "dev-1", "sensor_type": "temperature",
            "value": 45.0, "unit": "celsius"
        })
        assert r.status_code == 200
        assert r.json()["anomaly_detected"] is False
        assert r.json()["alarm_id"] is None   # ingen alarm ved normal måling

    def test_kritisk_maaling_opretter_alarm(self):
        r = client.post("/sensors/reading", headers=HEADERS, json={
            "device_id": "dev-2", "sensor_type": "temperature",
            "value": 99.0, "unit": "celsius"
        })
        assert r.status_code == 200
        data = r.json()
        assert data["anomaly_detected"] is True
        assert data["alarm_id"] is not None   # alarm skal være oprettet
        assert data["severity"] == "CRITICAL"

    def test_events_gemmes_i_database(self):
        # Hent event-historik – der skal være mindst ét event
        r = client.get("/sensors/events", headers=HEADERS)
        assert r.status_code == 200
        assert len(r.json()) > 0

    def test_alarm_kan_kv_itteres(self):
        # 1) Send en anomali for at få en alarm
        r = client.post("/sensors/reading", headers=HEADERS, json={
            "device_id": "dev-ack", "sensor_type": "vibration",
            "value": 15.0, "unit": "mm/s"
        })
        alarm_id = r.json()["alarm_id"]
        assert alarm_id is not None

        # 2) Kvitter alarmen
        r2 = client.patch(f"/alarms/{alarm_id}/acknowledge", headers=HEADERS)
        assert r2.status_code == 200
        assert r2.json()["acknowledged"] is True

    def test_stats_returnerer_korrekte_felter(self):
        r = client.get("/stats", headers=HEADERS)
        assert r.status_code == 200
        for felt in ("total_events", "total_anomalies", "total_alarms", "open_alarms"):
            assert felt in r.json()
