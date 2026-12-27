import json
import os
import stat
import tempfile
import unittest
from unittest import mock

from ps5link import monitor, settings, telemetry

CFG = {"host": "192.0.2.10"}
T0 = 1_800_000_000.0


def reading(**kw):
    data = {
        "online": True, "error": "", "hottest": {"sensor": "cpu", "celsius": 65.5},
        "fanPercent": 40.0, "cpuAvgPercent": 12.5, "powerWatts": 81.2, "fps": 60.0,
        "gameTitleId": "PPSA01234",
    }
    data.update(kw)
    return data


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        patcher = mock.patch.object(settings, "DATA_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.read = mock.patch.object(monitor, "read", return_value=reading())
        self.read_mock = self.read.start()
        self.addCleanup(self.read.stop)

    def path(self):
        return os.path.join(self.data, "telemetry.json")

    def write_file(self, content):
        with open(self.path(), "w", encoding="utf-8") as handle:
            handle.write(content)


class CollectTests(Base):
    def test_collect_stores_sample_with_expected_keys(self):
        res = telemetry.collect(CFG, now=T0)
        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["max"], telemetry.MAX_SAMPLES)
        sample = res["sample"]
        self.assertEqual(set(sample), {"t", "hottest", "fan", "cpu", "power", "fps", "game"})
        self.assertEqual(sample["t"], int(T0))
        self.assertEqual(sample["hottest"], 65.5)
        self.assertEqual(sample["fan"], 40.0)
        self.assertEqual(sample["cpu"], 12.5)
        self.assertEqual(sample["power"], 81.2)
        self.assertEqual(sample["fps"], 60.0)
        self.assertEqual(sample["game"], "PPSA01234")
        self.read_mock.assert_called_once_with(CFG)
        with open(self.path(), "r", encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertEqual(saved["version"], 1)
        self.assertEqual(len(saved["samples"]), 1)

    def test_collect_handles_missing_values(self):
        self.read_mock.return_value = reading(hottest=None, fanPercent=None, fps=None, gameTitleId="", powerWatts=None)
        res = telemetry.collect(CFG, now=T0)
        sample = res["sample"]
        self.assertIsNone(sample["hottest"])
        self.assertIsNone(sample["fan"])
        self.assertIsNone(sample["power"])
        self.assertIsNone(sample["fps"])
        self.assertEqual(sample["game"], "")
        self.assertEqual(sample["cpu"], 12.5)

    def test_collect_accepts_hottest_as_number(self):
        self.read_mock.return_value = reading(hottest=70)
        self.assertEqual(telemetry.collect(CFG, now=T0)["sample"]["hottest"], 70.0)

    def test_collect_offline_exporter_raises_telemetry_error(self):
        self.read_mock.return_value = {"online": False, "error": "Cannot reach ps5-exporter at 192.0.2.10:9100."}
        with self.assertRaises(telemetry.TelemetryError) as ctx:
            telemetry.collect(CFG, now=T0)
        self.assertIn("Cannot reach ps5-exporter", str(ctx.exception))
        self.assertFalse(os.path.exists(self.path()))

    def test_collect_monitor_error_becomes_telemetry_error(self):
        self.read_mock.side_effect = monitor.MonitorError("boom from monitor")
        with self.assertRaises(telemetry.TelemetryError) as ctx:
            telemetry.collect(CFG, now=T0)
        self.assertIn("boom from monitor", str(ctx.exception))

    def test_collect_cap_keeps_newest_samples(self):
        rows = [{"t": int(T0) - 1 - i, "hottest": 60.0, "fan": 30.0, "cpu": 10.0, "power": 70.0, "fps": None, "game": ""} for i in range(telemetry.MAX_SAMPLES + 20)]
        rows.sort(key=lambda r: r["t"])
        self.write_file(json.dumps({"version": 1, "samples": rows}))
        res = telemetry.collect(CFG, now=T0)
        self.assertEqual(res["count"], telemetry.MAX_SAMPLES)
        with open(self.path(), "r", encoding="utf-8") as handle:
            saved = json.load(handle)["samples"]
        self.assertEqual(len(saved), telemetry.MAX_SAMPLES)
        self.assertEqual(saved[-1]["t"], int(T0))
        self.assertEqual(saved[0]["t"], int(T0) - telemetry.MAX_SAMPLES + 1)

    def test_collect_prunes_samples_older_than_keep_hours(self):
        old = {"t": int(T0) - telemetry.KEEP_HOURS * 3600 - 5, "hottest": 50.0, "fan": 20.0, "cpu": 5.0, "power": 60.0, "fps": None, "game": ""}
        recent = {"t": int(T0) - 3600, "hottest": 61.0, "fan": 35.0, "cpu": 11.0, "power": 75.0, "fps": None, "game": ""}
        self.write_file(json.dumps({"version": 1, "samples": [old, recent]}))
        res = telemetry.collect(CFG, now=T0)
        self.assertEqual(res["count"], 2)
        with open(self.path(), "r", encoding="utf-8") as handle:
            saved = json.load(handle)["samples"]
        self.assertEqual([r["t"] for r in saved], [recent["t"], int(T0)])

    def test_collect_tolerates_corrupt_file(self):
        self.write_file("{not json at all")
        res = telemetry.collect(CFG, now=T0)
        self.assertEqual(res["count"], 1)

    def test_collect_tolerates_wrong_shape_and_bad_rows(self):
        self.write_file(json.dumps({"version": 1, "samples": [{"t": "x"}, "nope", {"t": 1, "hottest": "bad", "fan": None, "cpu": 5, "power": 1, "fps": 2, "game": 7}]}))
        res = telemetry.collect(CFG, now=T0)
        # the row with t=1 is older than KEEP_HOURS, so only the new sample stays
        self.assertEqual(res["count"], 1)

    def test_save_is_atomic_and_leaves_no_temp_file(self):
        telemetry.collect(CFG, now=T0)
        telemetry.collect(CFG, now=T0 + 60)
        names = sorted(os.listdir(self.data))
        self.assertEqual(names, ["telemetry.json"])
        mode = os.stat(self.path()).st_mode
        self.assertTrue(mode & stat.S_IRUSR)


class HistoryTests(Base):
    def seed(self):
        telemetry.collect(CFG, now=T0 - 8 * 3600)
        self.read_mock.return_value = reading(hottest=70.0, fanPercent=50.0, cpuAvgPercent=20.0, powerWatts=90.0, fps=30.0)
        telemetry.collect(CFG, now=T0 - 3600)
        self.read_mock.return_value = reading(hottest=80.0, fanPercent=None, cpuAvgPercent=30.0, powerWatts=95.0, fps=None)
        telemetry.collect(CFG, now=T0 - 60)

    def test_history_filters_by_hours_oldest_first(self):
        self.seed()
        res = telemetry.history(hours=2, now=T0)
        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 2)
        self.assertEqual(res["samples"][0]["t"], int(T0) - 3600)
        self.assertEqual(res["samples"][-1]["t"], int(T0) - 60)
        self.assertLess(res["samples"][0]["t"], res["samples"][1]["t"])

    def test_history_stats_leave_none_out(self):
        self.seed()
        res = telemetry.history(hours=2, now=T0)
        stats = res["stats"]
        self.assertEqual(stats["hottest"], {"min": 70.0, "max": 80.0, "avg": 75.0})
        self.assertEqual(stats["fan"], {"min": 50.0, "max": 50.0, "avg": 50.0})
        self.assertEqual(stats["cpu"], {"min": 20.0, "max": 30.0, "avg": 25.0})
        self.assertEqual(stats["power"], {"min": 90.0, "max": 95.0, "avg": 92.5})

    def test_history_full_window_includes_older_sample(self):
        self.seed()
        res = telemetry.history(hours=12, now=T0)
        self.assertEqual(res["count"], 3)

    def test_history_stats_are_none_when_no_values(self):
        self.read_mock.return_value = reading(hottest=None, fanPercent=None, cpuAvgPercent=None, powerWatts=None, fps=None)
        telemetry.collect(CFG, now=T0)
        res = telemetry.history(hours=1, now=T0)
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["stats"], {"hottest": None, "fan": None, "cpu": None, "power": None})

    def test_history_empty_when_no_file(self):
        res = telemetry.history(now=T0)
        self.assertEqual(res["samples"], [])
        self.assertEqual(res["count"], 0)
        self.assertEqual(res["stats"], {"hottest": None, "fan": None, "cpu": None, "power": None})

    def test_history_empty_with_corrupt_file(self):
        self.write_file("[]")
        res = telemetry.history(now=T0)
        self.assertEqual(res["count"], 0)

    def test_history_rejects_bad_hours(self):
        with self.assertRaises(telemetry.TelemetryError):
            telemetry.history(hours=0)
        with self.assertRaises(telemetry.TelemetryError):
            telemetry.history(hours="abc")
        res = telemetry.history(hours=1000, now=T0)
        self.assertEqual(res["hours"], telemetry.KEEP_HOURS)

    def test_history_excludes_future_samples(self):
        telemetry.collect(CFG, now=T0 + 3600)
        res = telemetry.history(hours=2, now=T0)
        self.assertEqual(res["count"], 0)


class ClearAndPrometheusTests(Base):
    def test_clear_empties_history(self):
        telemetry.collect(CFG, now=T0)
        res = telemetry.clear()
        self.assertTrue(res["ok"])
        self.assertTrue(res["message"])
        self.assertEqual(telemetry.history(now=T0)["count"], 0)

    def test_prometheus_empty(self):
        text = telemetry.prometheus(now=T0)
        self.assertIn("# no samples yet", text)
        self.assertIn("ps5_aio_studio_samples_total 0", text)
        self.assertTrue(text.endswith("\n"))
        for line in text.splitlines():
            if line and not line.startswith("#"):
                parts = line.split(" ")
                self.assertEqual(len(parts), 2, line)
                float(parts[1])

    def test_prometheus_with_samples(self):
        self.read_mock.return_value = reading(hottest=66.5, fanPercent=42.0, cpuAvgPercent=13.5, powerWatts=82.0, fps=59.5)
        telemetry.collect(CFG, now=T0 - 120)
        self.read_mock.return_value = reading(hottest=71.25, fanPercent=55.0, cpuAvgPercent=18.0, powerWatts=88.5, fps=None)
        telemetry.collect(CFG, now=T0 - 10)
        text = telemetry.prometheus(hours=1, now=T0)
        lines = {}
        for line in text.splitlines():
            if not line or line.startswith("#"):
                continue
            name, value = line.split(" ")
            lines[name] = float(value)
        self.assertEqual(lines["ps5_aio_studio_hottest_celsius"], 71.25)
        self.assertEqual(lines["ps5_aio_studio_fan_percent"], 55.0)
        self.assertEqual(lines["ps5_aio_studio_cpu_percent"], 18.0)
        self.assertEqual(lines["ps5_aio_studio_power_watts"], 88.5)
        self.assertEqual(lines["ps5_aio_studio_samples_total"], 2)
        self.assertNotIn("ps5_aio_studio_fps", lines)
        self.assertIn("# TYPE ps5_aio_studio_hottest_celsius gauge", text)
        self.assertNotIn("# no samples yet", text)
        self.assertTrue(text.endswith("\n"))

    def test_prometheus_skips_missing_latest_value(self):
        self.read_mock.return_value = reading(hottest=None, fanPercent=33.0, cpuAvgPercent=None, powerWatts=None, fps=None)
        telemetry.collect(CFG, now=T0)
        text = telemetry.prometheus(now=T0)
        names = [line.split(" ")[0] for line in text.splitlines() if line and not line.startswith("#")]
        self.assertEqual(names, ["ps5_aio_studio_fan_percent", "ps5_aio_studio_samples_total"])


if __name__ == "__main__":
    unittest.main()
