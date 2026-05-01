# =============================================================================
# models.py – Databasemodeller (ORM)
#
# SQLAlchemy bruges som ORM (Object Relational Mapper), dvs. Python-klasser
# repræsenterer databasetabeller. FastAPI/SQLAlchemy opretter tabellerne
# automatisk ved opstart via Base.metadata.create_all() i main.py.
#
# To tabeller:
#   SensorEvent  – persisterer alle indkommende sensorhændelser (domain events)
#   Alarm        – persisterer alarmer oprettet ved anomalidetektion
# =============================================================================

from sqlalchemy import Column, Integer, Float, String, Boolean, DateTime, ForeignKey
from sqlalchemy.ext.declarative import declarative_base

# Base-klasse som alle modeller arver fra
Base = declarative_base()


class SensorEvent(Base):
    """
    Repræsenterer domain eventet 'SensorValueReceived'.

    Hver gang et IoT-device sender en sensorværdi til API'et,
    gemmes den her – uanset om der er anomali eller ej.
    Dette sikrer fuld sporbarhed (audit trail).
    """
    __tablename__ = "sensor_events"

    id              = Column(Integer, primary_key=True, index=True)
    device_id       = Column(String,  index=True, nullable=False)  # fx "device-001"
    sensor_type     = Column(String,  nullable=False)              # fx "temperature"
    value           = Column(Float,   nullable=False)              # den målte værdi
    unit            = Column(String,  nullable=True)               # fx "celsius"
    anomaly_detected= Column(Boolean, default=False)               # True = anomali fundet
    threshold_min   = Column(Float,   nullable=True)               # nedre grænse brugt
    threshold_max   = Column(Float,   nullable=True)               # øvre grænse brugt
    timestamp       = Column(DateTime,nullable=False)              # tidspunkt for måling


class Alarm(Base):
    """
    Repræsenterer domain eventet 'AnomalyDetected'.

    Oprettes kun når en sensorværdi overskrider en tærskel.
    Knyttet til et SensorEvent via sensor_event_id (foreign key).
    Kan kvitteres (acknowledged) af en operatør.
    """
    __tablename__ = "alarms"

    id               = Column(Integer,  primary_key=True, index=True)
    sensor_event_id  = Column(Integer,  ForeignKey("sensor_events.id"), nullable=False)
    device_id        = Column(String,   index=True, nullable=False)
    sensor_type      = Column(String,   nullable=False)
    value            = Column(Float,    nullable=False)
    severity         = Column(String,   nullable=False)   # LOW / MEDIUM / HIGH / CRITICAL
    message          = Column(String,   nullable=False)   # menneskelæsbar alarmtekst
    acknowledged     = Column(Boolean,  default=False)    # er alarmen håndteret?
    acknowledged_at  = Column(DateTime, nullable=True)    # tidspunkt for kvittering
    timestamp        = Column(DateTime, nullable=False)
