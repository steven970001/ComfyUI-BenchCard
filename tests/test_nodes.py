import csv
import json
import tempfile
import unittest
from pathlib import Path

import nodes as N

PROMPT = {
    "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sdxl/base_1.0.safetensors"}},
    "10": {"class_type": "LoraLoader", "inputs": {"lora_name": "detail.safetensors", "model": ["4", 0]}},
    "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 1024, "height": 768, "batch_size": 2}},
    "3": {"class_type": "KSampler", "inputs": {"steps": 30, "cfg": 6.5, "sampler_name": "euler",
                                              "scheduler": "karras", "denoise": 1.0, "model": ["10", 0]}},
    "11": {"class_type": "KSamplerAdvanced", "inputs": {"steps": 30, "start_at_step": 20, "end_at_step": 10000,
                                                      "cfg": 6.5, "sampler_name": "euler", "scheduler": "karras"}},
}
ENV = {"gpu": "NVIDIA GeForce RTX 5090", "vram_total_gb": 31.4, "driver": "591.44", "torch": "2.12.1+cu130",
       "cuda": "13.0", "comfyui": "0.27.0", "python": "3.12.9", "os": "Windows 11"}


class TestParse(unittest.TestCase):
    def test_models_and_settings(self):
        wf = N.parse_workflow(PROMPT)
        self.assertEqual(wf["models"], ["sdxl/base_1.0.safetensors", "detail.safetensors"])
        self.assertEqual((wf["width"], wf["height"], wf["batch"]), (1024, 768, 2))
        self.assertEqual(len(wf["samplers"]), 2)
        self.assertEqual(N.total_steps(wf["samplers"]), 30 + 10)  # advanced sampler runs 20..30

    def test_linked_inputs_ignored(self):
        wf = N.parse_workflow({"1": {"class_type": "KSampler", "inputs": {"steps": ["9", 0], "cfg": 7}}})
        self.assertNotIn("steps", wf["samplers"][0])
        self.assertIsNone(N.total_steps(wf["samplers"]))

    def test_video_length(self):
        wf = N.parse_workflow({"1": {"class_type": "EmptyHunyuanLatentVideo",
                                     "inputs": {"width": 832, "height": 480, "length": 81, "batch_size": 1}}})
        self.assertEqual(wf["frames"], 81)

    def test_bad_input(self):
        self.assertEqual(N.parse_workflow(None)["models"], [])
        self.assertEqual(N.parse_workflow({"x": "not a node"})["samplers"], [])


class TestRecord(unittest.TestCase):
    def rec(self, elapsed=8.0, cold=False):
        return N.build_record("sdxl", ENV, N.parse_workflow(PROMPT), elapsed, 12 * 1024 ** 3, 14 * 1024 ** 3, 2,
                              cold, "test", gpu_peak_used=20 * 1024 ** 3, gpu_used_at_start=5 * 1024 ** 3)

    def test_numbers(self):
        r = self.rec()
        self.assertEqual(r["schema"], N.SCHEMA)
        self.assertEqual(r["result"]["it_s_approx"], 5.0)  # 40 steps / 8 s
        self.assertEqual(r["result"]["sec_per_item"], 4.0)  # batch 2
        self.assertEqual(r["result"]["peak_alloc_gb"], 12.0)
        json.dumps(r)  # serialisable

    def test_card_languages(self):
        zh = N.format_card(self.rec(), "zh-TW")
        en = N.format_card(self.rec(cold=True), "en")
        self.assertIn("RTX 5090", zh)
        self.assertIn("1024×768", zh)
        self.assertIn("PyTorch 顯存峰值: 12.0 GB", zh)
        self.assertIn("整張 GPU 已用峰值: 20.0 GB", zh)
        self.assertIn("at start 5.0 GB", en)
        self.assertIn("暖機後", zh)
        self.assertIn("cold (includes model load)", en)
        self.assertIn("≈5.0 it/s", en)

    def test_missing_start(self):
        r = N.build_record("x", {}, N.parse_workflow({}), None, None, None, 1, None)
        card = N.format_card(r, "en")
        self.assertIn("No BenchCard Start", card)
        self.assertIsNone(r["result"]["it_s_approx"])

    def test_csv_and_jsonl(self):
        with tempfile.TemporaryDirectory() as d:
            for _ in range(2):
                csv_path, jsonl = N.append_records(Path(d), self.rec())
            with open(csv_path, encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            self.assertEqual(list(rows[0].keys()), N.CSV_COLUMNS)
            self.assertEqual(rows[0]["gpu"], "NVIDIA GeForce RTX 5090")
            self.assertEqual(len(Path(jsonl).read_text(encoding="utf-8").splitlines()), 2)


class TestNodes(unittest.TestCase):
    def test_start_end_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            import os
            os.environ["BENCHCARD_OUTPUT_DIR"] = d
            try:
                payload = object()
                (out,) = N.BenchCardStart().run(payload, "t1")
                self.assertIs(out, payload)
                res = N.BenchCardEnd().run(payload, "t1", "en", True, "", PROMPT, "7")
                self.assertIs(res["result"][0], payload)
                rec = json.loads(res["result"][2])
                self.assertGreaterEqual(rec["result"]["elapsed_s"], 0)
                self.assertEqual(rec["run_index"], 1)
                torch = N._torch()
                if torch is not None and torch.cuda.is_available():
                    self.assertIsNotNone(rec["result"]["gpu_peak_used_gb"])
                    self.assertGreaterEqual(rec["result"]["gpu_peak_used_gb"], rec["result"]["gpu_used_at_start_gb"])
                self.assertTrue((Path(d) / "benchcards.csv").exists())
                res2 = N.BenchCardEnd().run(payload, "t1", "en", False, "", PROMPT, "7")
                self.assertIn("No BenchCard Start", res2["result"][1])
            finally:
                del os.environ["BENCHCARD_OUTPUT_DIR"]

    def test_sampler_tracks_peak(self):
        class FakeCuda:
            def __init__(self):
                self.vals = iter([(8, 10), (3, 10), (6, 10)] + [(7, 10)] * 1000)

            def mem_get_info(self, _dev):
                return next(self.vals)

        class FakeTorch:
            cuda = FakeCuda()

        s = N.GpuMemorySampler(FakeTorch, 0)
        import time
        time.sleep(0.3)
        peak, start = s.stop()
        self.assertEqual(start, 2)
        self.assertEqual(peak, 7)

    def test_any_type(self):
        self.assertFalse(N.ANY != "LATENT")

    def test_mappings(self):
        self.assertEqual(set(N.NODE_CLASS_MAPPINGS), set(N.NODE_DISPLAY_NAME_MAPPINGS))
        for cls in N.NODE_CLASS_MAPPINGS.values():
            self.assertIsInstance(cls.INPUT_TYPES(), dict)
            self.assertTrue(hasattr(cls, cls.FUNCTION))

    def test_system_info(self):
        (text,) = N.BenchCardSystemInfo().run()["result"]
        self.assertIn("python:", text)


if __name__ == "__main__":
    unittest.main()
