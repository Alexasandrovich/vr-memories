"""Hardware policy and scheduling tests. CUDA is simulated in CPU CI."""
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import album_hardware as hw
from photo_album import PhotoAlbum
import sharp_volume


class HardwareTests(unittest.TestCase):
    def test_quota_and_memory_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cpu.max").write_text("100000 100000")
            (root / "memory.max").write_text(str(hw.GIB))
            self.assertEqual(hw.limits(root), (1, hw.GIB))

    def test_only_usable_gpus_sorted_by_free_memory(self):
        cuda = Mock()
        cuda.device_count.return_value = 4
        cuda.get_device_name.return_value = "test card"
        cuda.mem_get_info.side_effect = [(10*hw.GIB, 16*hw.GIB), (3*hw.GIB, 16*hw.GIB),
                                         RuntimeError("unavailable"), (14*hw.GIB, 16*hw.GIB)]
        self.assertEqual(hw.cuda_devices(cuda), ["cuda:3", "cuda:0"])
        cuda.is_available.return_value = False
        self.assertEqual(hw.cuda_devices(cuda), [])

    def test_failed_device_retries_same_input_and_disables_itself(self):
        pixels = object()
        with patch.object(sharp_volume, "_failed", set()), patch.object(sharp_volume, "infer") as infer, \
                patch("torch.cuda.device"), patch("torch.cuda.empty_cache"):
            infer.side_effect = [RuntimeError("out of memory"), "ok", "second"]
            self.assertEqual(sharp_volume.dispatch("cuda:1", pixels, .7), "ok")
            self.assertEqual(sharp_volume.dispatch("cuda:1", pixels, .7), "second")
            self.assertEqual([c.args for c in infer.call_args_list],
                             [("cuda:1", pixels, .7), ("cpu", pixels, .7), ("cpu", pixels, .7)])

    def test_parallel_jobs_use_distinct_cards_and_deduplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for i, contents in enumerate((b"one", b"two", b"three", b"three")):
                (folder / f"{i}.jpg").write_bytes(contents)
            album = PhotoAlbum(folder, folder / "out", True, ["cuda:0", "cuda:1"])
            self.addCleanup(album.worker.shutdown)
            jobs = []
            barrier = threading.Barrier(2, timeout=5)

            def build(photo, key, target, progress, device):
                jobs.append((key, device))
                if len(jobs) <= 2:
                    barrier.wait()
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch()

            with patch.object(sharp_volume, "build_volume", build):
                album.prepare_all()
            self.assertFalse(barrier.broken)
            self.assertEqual({dev for _, dev in jobs[:2]}, {"cuda:0", "cuda:1"})
            self.assertEqual(len(jobs), 3)
            self.assertEqual(len({key for key, _ in jobs}), 3)
            self.assertTrue(all(album.status(k)["state"] == "ready" for k, _ in jobs))


if __name__ == "__main__":
    unittest.main()
