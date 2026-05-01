# =============================================================================
# logic.py – Domænelogik: Threshold-check (beslutningsmotor)
#
# Dette er kernen i Predictive Maintenance-domænet.
# Filen indeholder de forretningsregler, der afgør, om en sensorværdi
# er normal eller udgør en anomali – og i givet fald hvor alvorlig den er.
#
# Kobling til DDD: dette svarer til "domain services" i Domain-Driven Design.
# Logikken er isoleret fra API og database, så den kan testes uafhængigt.
# =============================================================================

# Tærskelværdier (thresholds) per sensortype
# Struktur: { "sensortype": { min, max, unit, critical_delta } }
# critical_delta = afvigelse (fra grænse) der udløser CRITICAL-alarm
THRESHOLDS = {
    "temperature": {"min": 0.0,  "max": 80.0, "unit": "celsius", "critical_delta": 15.0},
    "vibration":   {"min": 0.0,  "max": 4.5,  "unit": "mm/s",    "critical_delta": 3.0},
    "pressure":    {"min": 0.8,  "max": 6.0,  "unit": "bar",     "critical_delta": 2.0},
    "humidity":    {"min": 20.0, "max": 85.0, "unit": "%",       "critical_delta": 20.0},
}

# Fallback hvis sensortypen ikke kendes
DEFAULT_THRESHOLD = {"min": 0.0, "max": 100.0, "unit": "ukendt", "critical_delta": 30.0}


def _get_severity(value: float, t_min: float, t_max: float, critical_delta: float) -> str:
    """
    Beregner alvorlighed baseret på, hvor langt værdien er uden for grænsen.

    Skala:
      CRITICAL  – afvigelse >= critical_delta
      HIGH      – afvigelse >= 50% af critical_delta
      MEDIUM    – afvigelse >= 20% af critical_delta
      LOW       – afvigelse < 20% af critical_delta
    """
    deviation = (t_min - value) if value < t_min else (value - t_max)

    if deviation >= critical_delta:
        return "CRITICAL"
    elif deviation >= critical_delta * 0.5:
        return "HIGH"
    elif deviation >= critical_delta * 0.2:
        return "MEDIUM"
    else:
        return "LOW"


def evaluate_sensor_value(sensor_type: str, value: float) -> dict:
    """
    Hoved-beslutningsfunktion: udfører threshold-check på en sensorværdi.

    Returnerer en dict med:
      - anomaly (bool)       : om der er en anomali
      - threshold_min/max    : de grænser der blev brugt
      - severity (str)       : LOW / MEDIUM / HIGH / CRITICAL
      - message (str)        : menneskelæsbar beskrivelse til alarm
    """
    cfg = THRESHOLDS.get(sensor_type.lower(), DEFAULT_THRESHOLD)
    t_min = cfg["min"]
    t_max = cfg["max"]
    unit = cfg["unit"]
    critical_delta = cfg["critical_delta"]

    # Ingen anomali: værdien er inden for sikre grænser
    if t_min <= value <= t_max:
        return {
            "anomaly": False,
            "threshold_min": t_min,
            "threshold_max": t_max,
        }

    # Anomali: beregn alvorlighed og byg besked
    severity = _get_severity(value, t_min, t_max, critical_delta)
    direction = "over maksimum" if value > t_max else "under minimum"
    limit = t_max if value > t_max else t_min

    message = (
        f"[{severity}] {sensor_type.capitalize()} måling {value} {unit} er "
        f"{direction} (grænse: {limit} {unit}). Inspektion anbefales."
    )

    return {
        "anomaly": True,
        "severity": severity,
        "message": message,
        "threshold_min": t_min,
        "threshold_max": t_max,
    }
