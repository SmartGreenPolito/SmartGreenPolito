import json
import os

REQUIRED_KEYS = [
    "greenhouse_id",
    "sensor_id",
    "sensor_type",
    "timestamp",
    "value",
    "unit",
]

TEXT_KEYS = [
    "greenhouse_id",
    "sensor_id",
    "sensor_type",
    "timestamp",
    "unit",
]


def check_measurement(measurement):
    if not isinstance(measurement, dict):
        raise ValueError("Measurement must be a dictionary.")

    for key in REQUIRED_KEYS:
        if key not in measurement or measurement[key] is None:
            raise ValueError("Missing field: " + key)

    for key in TEXT_KEYS:
        text = measurement[key]
        if not isinstance(text, str) or text.strip() == "":
            raise ValueError("Invalid text field: " + key)

    value = measurement["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Value must be a number.")


def save_measurement(measurement, file_path):
    check_measurement(measurement)

    folder = os.path.dirname(file_path)
    if folder:
        os.makedirs(folder, exist_ok=True)

    record = {
        "greenhouse_id": measurement["greenhouse_id"],
        "sensor_id": measurement["sensor_id"],
        "sensor_type": measurement["sensor_type"],
        "timestamp": measurement["timestamp"],
        "value": measurement["value"],
        "unit": measurement["unit"],
    }

    line = json.dumps(record, ensure_ascii=False)
    with open(file_path, "a", encoding="utf-8") as file:
        file.write(line + "\n")
