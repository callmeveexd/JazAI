import json
import tempfile
import unittest
from pathlib import Path

from app.core.model_advisor import (
    DEFAULT_CATALOG, Hardware, advise, evaluate, format_report, load_catalog, parse_nvidia_smi,
)


def machine(ram=16.0, cores=8, vram=None, disk=200.0, other=None):
    return Hardware(
        os_name="Test", cpu_name="Test CPU", logical_cores=cores,
        ram_total_gb=ram, ram_available_gb=ram / 2, disk_free_gb=disk, disk_path="C:\\",
        gpu_name="Test GPU" if vram else None, gpu_vram_gb=vram, other_gpus=other or [],
    )


class ModelAdvisorTests(unittest.TestCase):

    def test_small_computer_gets_smallest_model(self):
        advice = advise(machine(ram=8.0, cores=4), DEFAULT_CATALOG)
        self.assertEqual(advice.recommended.entry.tag, "qwen3.5:0.8b")

    def test_mid_computer_without_gpu_stays_modest(self):
        advice = advise(machine(ram=16.0, cores=8), DEFAULT_CATALOG)
        self.assertEqual(advice.recommended.entry.tag, "qwen3.5:4b")
        self.assertIn("qwen3.5:9b", [f.entry.tag for f in advice.alternatives])

    def test_few_cores_cap_cpu_model_at_2b(self):
        advice = advise(machine(ram=16.0, cores=4), DEFAULT_CATALOG)
        self.assertEqual(advice.recommended.entry.tag, "qwen3.5:2b")

    def test_gpu_with_12gb_gets_9b_on_the_card(self):
        advice = advise(machine(ram=32.0, vram=12.0), DEFAULT_CATALOG)
        self.assertEqual(advice.recommended.entry.tag, "qwen3.5:9b")
        self.assertEqual(advice.recommended.where, "graphics card")

    def test_tight_fit_is_not_recommended_over_comfortable_one(self):
        advice = advise(machine(ram=64.0, vram=24.0), DEFAULT_CATALOG)
        self.assertEqual(advice.recommended.entry.tag, "qwen3.5:9b")
        tight = [f for f in advice.alternatives if f.entry.tag == "qwen3.5:27b"]
        self.assertEqual(tight[0].margin, "tight")

    def test_not_enough_disk_blocks_recommendation(self):
        advice = advise(machine(ram=32.0, vram=12.0, disk=8.0), DEFAULT_CATALOG)
        self.assertNotEqual(advice.recommended.entry.tag, "qwen3.5:9b")
        self.assertTrue(any("disk" in w.lower() for w in advice.warnings))

    def test_nothing_fits(self):
        advice = advise(machine(ram=4.0, cores=2), DEFAULT_CATALOG)
        self.assertIsNone(advice.recommended)
        self.assertTrue(advice.warnings)

    def test_current_model_assessment(self):
        big = advise(machine(ram=32.0, vram=12.0), DEFAULT_CATALOG, "qwen3.5:2b")
        self.assertEqual(big.current["status"], "upgrade_possible")
        small = advise(machine(ram=8.0, cores=4), DEFAULT_CATALOG, "qwen3.5:27b")
        self.assertEqual(small.current["status"], "too_large")
        unknown = advise(machine(), DEFAULT_CATALOG, "llama-something")
        self.assertEqual(unknown.current["status"], "unknown")

    def test_latest_alias_maps_to_9b(self):
        advice = advise(machine(ram=32.0, vram=12.0), DEFAULT_CATALOG, "qwen3.5:latest")
        self.assertEqual(advice.current["tag"], "qwen3.5:9b")

    def test_non_nvidia_gpu_is_noted_and_cpu_assumed(self):
        advice = advise(machine(ram=16.0, other=["AMD Radeon RX 7800"]), DEFAULT_CATALOG)
        self.assertTrue(any("not NVIDIA" in w for w in advice.warnings))
        self.assertIn("memory (CPU)", advice.recommended.where)

    def test_parse_nvidia_smi_picks_largest_card(self):
        name, vram = parse_nvidia_smi("NVIDIA GeForce GTX 1050, 2048\nNVIDIA GeForce RTX 4070, 12282\n")
        self.assertEqual(name, "NVIDIA GeForce RTX 4070")
        self.assertAlmostEqual(vram, 12282 / 1024)
        self.assertEqual(parse_nvidia_smi("garbage"), (None, None))

    def test_catalog_override_and_bad_file(self):
        with tempfile.TemporaryDirectory() as folder:
            good = Path(folder) / "good.json"
            good.write_text(json.dumps([{"tag": "x:1b", "params_b": 1, "download_gb": 1}]), encoding="utf-8")
            catalog, notes = load_catalog(good)
            self.assertEqual([e.tag for e in catalog], ["x:1b"])
            bad = Path(folder) / "bad.json"
            bad.write_text("not json", encoding="utf-8")
            catalog, notes = load_catalog(bad)
            self.assertEqual(len(catalog), len(DEFAULT_CATALOG))
            self.assertTrue(notes)

    def test_report_mentions_key_facts(self):
        text = format_report(advise(machine(ram=16.0), DEFAULT_CATALOG, "qwen3.5:2b"), installed={"qwen3.5:2b"})
        self.assertIn("Recommended:", text)
        self.assertIn("nothing is downloaded", text)
        self.assertIn("Current model:", text)

    def test_evaluate_returns_none_when_too_big(self):
        entry = [e for e in DEFAULT_CATALOG if e.tag == "qwen3.5:122b"][0]
        self.assertIsNone(evaluate(machine(ram=32.0, vram=12.0), entry))

    def test_low_free_memory_warns(self):
        hw = machine(ram=16.0, cores=8)
        hw.ram_available_gb = 3.2
        advice = advise(hw, DEFAULT_CATALOG)
        self.assertTrue(any("free right now" in w for w in advice.warnings))
        hw.ram_available_gb = 12.0
        self.assertFalse(any("free right now" in w for w in advise(hw, DEFAULT_CATALOG).warnings))


if __name__ == "__main__":
    unittest.main()
