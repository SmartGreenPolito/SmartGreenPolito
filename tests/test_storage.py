import json
import os
import sys
import tempfile
import unittest

controller_dir = os.path.join(os.path.dirname(__file__), "..", "greenhouse-controller")
sys.path.insert(0, os.path.abspath(controller_dir))

from storage import save_measurement


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.example = {
            "greenhouse_id": "GH001",
            "sensor_id": "TEMP01",
            "sensor_type": "temperature",
            "timestamp": "2026-10-02T10:30:15Z",
            "value": 24.7,
            "unit": "°C",
        }

    def test_save_single_measurement(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = os.path.join(tmp_dir, "data.jsonl")
            save_measurement(self.example, path)

            with open(path, "r", encoding="utf-8") as file:
                lines = file.read().splitlines()

            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0]), self.example)

    def test_keep_previous_measurements(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = os.path.join(tmp_dir, "data.jsonl")
            second = self.example.copy()
            second["timestamp"] = "2026-10-02T10:35:15Z"
            second["value"] = 25.1

            save_measurement(self.example, path)
            save_measurement(second, path)

            with open(path, "r", encoding="utf-8") as file:
                lines = file.read().splitlines()

            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[0]), self.example)
            self.assertEqual(json.loads(lines[1]), second)

    def test_missing_field_raises_error(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = os.path.join(tmp_dir, "data.jsonl")
            bad_record = self.example.copy()
            del bad_record["timestamp"]

            with self.assertRaises(ValueError):
                save_measurement(bad_record, path)

            self.assertFalse(os.path.exists(path))

    def test_non_numeric_value_raises_error(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = os.path.join(tmp_dir, "data.jsonl")
            bad_record = self.example.copy()
            bad_record["value"] = "warm"

            with self.assertRaises(ValueError):
                save_measurement(bad_record, path)

            self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
