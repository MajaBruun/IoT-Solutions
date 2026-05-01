# =============================================================================
# main.py – FastAPI applikationens indgangspunkt
#
# Denne fil definerer alle API-endpoints (ruter) og sætter appen op.
# FastAPI håndterer HTTP-requests og returnerer JSON-responses.
# =============================================================================

from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from datetime import datetime
from typing import Optional
import logging

# Lokale moduler (se de øvrige filer i /app)
from .database import get_db, engine
from .models import Base, SensorEvent, Alarm
from .schemas import SensorValueInput, SensorEventResponse, AlarmResponse, HealthResponse
from .logic import evaluate_sensor_value

# Konfigurer logging – vises i terminal og container-logs
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Opret databasetabeller automatisk ved opstart (baseret på models.py)
Base.metadata.create_all(bind=engine)

# Initialiser FastAPI-appen med metadata til Swagger-dokumentationen
app = FastAPI(
    title="Predictive Maintenance API",
    description="REST API til IoT-sensordata, anomalidetektion og alarmstyring",
    version="1.0.0"
)

# CORS-middleware tillader, at frontends og IoT-klienter fra andre domæner
# kan kalde API'et (vigtigt for Raspberry Pi og Postman-tests)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simpel API-nøgle til autentificering
# I produktion ville denne ligge i en environment-variabel / Azure Key Vault
API_KEY = "iot-demo-key-2024"

def verify_api_key(x_api_key: str = Header(...)):
    """Dependency: tjekker at request indeholder korrekt API-nøgle i header."""
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Ugyldig API-nøgle")
    return x_api_key


# ── Endpoint 1: Health check ──────────────────────────────────────────────────

@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check():
    """
    Simpel liveness-check.
    Bruges af Docker/Azure til at bekræfte, at containeren kører.
    """
    return HealthResponse(status="ok", timestamp=datetime.utcnow())


# ── Endpoint 2: Modtag sensorværdi (hoved-endpoint) ──────────────────────────

@app.post("/sensors/reading", response_model=SensorEventResponse, tags=["Sensorer"])
def receive_sensor_reading(
    payload: SensorValueInput,        # JSON-body valideres automatisk via Pydantic
    db: Session = Depends(get_db),    # Dependency injection: åbner DB-session
    api_key: str = Depends(verify_api_key)
):
    """
    Modtager en sensorværdi fra et IoT-device.

    Flow (Event → Beslutning → Handling):
      1. SensorValueReceived  – logg og gem event
      2. Threshold-check      – er værdien inden for sikre grænser?
      3. AnomalyDetected      – hvis nej: opret alarm og notifikation
    """
    logger.info(f"[EVENT] SensorValueReceived | device={payload.device_id} | "
                f"type={payload.sensor_type} | value={payload.value}")

    # BESLUTNING: kald domænelogik (se logic.py)
    result = evaluate_sensor_value(payload.sensor_type, payload.value)

    # PERSISTERING: gem domain event i databasen
    event = SensorEvent(
        device_id=payload.device_id,
        sensor_type=payload.sensor_type,
        value=payload.value,
        unit=payload.unit,
        anomaly_detected=result["anomaly"],
        threshold_min=result["threshold_min"],
        threshold_max=result["threshold_max"],
        timestamp=datetime.utcnow()
    )
    db.add(event)
    db.flush()  # Hent event.id uden at committe endnu

    # HANDLING: opret alarm hvis anomali blev detekteret
    alarm_id = None
    if result["anomaly"]:
        logger.warning(f"[EVENT] AnomalyDetected | device={payload.device_id} | "
                       f"severity={result['severity']}")

        alarm = Alarm(
            sensor_event_id=event.id,
            device_id=payload.device_id,
            sensor_type=payload.sensor_type,
            value=payload.value,
            severity=result["severity"],
            message=result["message"],
            acknowledged=False,
            timestamp=datetime.utcnow()
        )
        db.add(alarm)
        db.flush()
        alarm_id = alarm.id
        logger.info(f"[ACTION] Alarm oprettet | alarm_id={alarm_id}")

    db.commit()  # Gem alt i én transaktion

    # Returner struktureret response (defineret i schemas.py)
    return SensorEventResponse(
        event_id=event.id,
        device_id=payload.device_id,
        sensor_type=payload.sensor_type,
        value=payload.value,
        unit=payload.unit,
        anomaly_detected=result["anomaly"],
        severity=result.get("severity"),
        message=result.get("message"),
        alarm_id=alarm_id,
        timestamp=event.timestamp
    )


# ── Endpoint 3: Hent seneste events ──────────────────────────────────────────

@app.get("/sensors/events", response_model=list[SensorEventResponse], tags=["Sensorer"])
def list_sensor_events(
    limit: int = 50,
    device_id: Optional[str] = None,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    """Returnerer de seneste sensorhændelser. Kan filtreres på device_id."""
    query = db.query(SensorEvent).order_by(SensorEvent.timestamp.desc())
    if device_id:
        query = query.filter(SensorEvent.device_id == device_id)
    return query.limit(limit).all()


# ── Endpoint 4: Hent alarmer ──────────────────────────────────────────────────

@app.get("/alarms", response_model=list[AlarmResponse], tags=["Alarmer"])
def list_alarms(
    acknowledged: Optional[bool] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    """Returnerer alarmer. Brug ?acknowledged=false for kun åbne alarmer."""
    query = db.query(Alarm).order_by(Alarm.timestamp.desc())
    if acknowledged is not None:
        query = query.filter(Alarm.acknowledged == acknowledged)
    return query.limit(limit).all()


# ── Endpoint 5: Kvitter en alarm ──────────────────────────────────────────────

@app.patch("/alarms/{alarm_id}/acknowledge", response_model=AlarmResponse, tags=["Alarmer"])
def acknowledge_alarm(
    alarm_id: int,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    """Markerer en alarm som kvitteret (acknowledged)."""
    alarm = db.query(Alarm).filter(Alarm.id == alarm_id).first()
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm ikke fundet")

    alarm.acknowledged = True
    alarm.acknowledged_at = datetime.utcnow()
    db.commit()
    db.refresh(alarm)
    logger.info(f"[ACTION] Alarm kvitteret | alarm_id={alarm_id}")
    return alarm


# ── Endpoint 6: Statistik ─────────────────────────────────────────────────────

@app.get("/stats", tags=["System"])
def get_stats(
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    """Returnerer aggregerede tal til dashboard."""
    return {
        "total_events":    db.query(SensorEvent).count(),
        "total_anomalies": db.query(SensorEvent).filter(SensorEvent.anomaly_detected == True).count(),
        "total_alarms":    db.query(Alarm).count(),
        "open_alarms":     db.query(Alarm).filter(Alarm.acknowledged == False).count(),
    }
