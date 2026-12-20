"""Exercise Linux launcher decisions without downloading images or requiring drivers."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

LAUNCHER = Path(__file__).resolve().parents[1] / "Start Album.command"


class LauncherTests(unittest.TestCase):
    def run_launcher(self, free="14000", runtime="nvidia", driver="0", backend="auto"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, script in {
                "uname": 'if [ "$1" = -m ]; then echo x86_64; else echo Linux; fi',
                "nvidia-smi": 'echo "$FREE"',
                "docker": r"""
                case "$1" in
                    info) echo "\"$RUNTIME\"" ;;
                    image) echo 1 ;;
                    run) echo "$@"; if [ "$3" = --gpus ]; then exit "$DRIVER"; fi ;;
                    *) exit 1 ;;
                esac""",
            }.items():
                path = root / name
                path.write_text("#!/bin/sh\n" + script)
                path.chmod(0o700)
            env = dict(PATH=f"{tmp}:" + os.environ["PATH"], VR_LAN_ADDRESS="192.168.1.23",
                       FREE=free, RUNTIME=runtime, DRIVER=driver, VR_BACKEND=backend)
            return subprocess.check_output(["bash", LAUNCHER, tmp], env=env, text=True)

    def test_multiple_gpus(self):
        output = self.run_launcher("3000\n9000\n15000")
        self.assertIn("--init --gpus all -e VR_BACKEND=cuda", output)
        self.assertIn("album:portable-cuda", output)

    def test_unavailable_runtime_and_driver(self):
        for kwargs in ({"runtime": "runc"}, {"driver": "1"}):
            self.assertIn("--init -e VR_BACKEND=cpu", self.run_launcher(**kwargs))

    def test_busy_cards_and_explicit_cpu_skip_cuda(self):
        for kwargs in ({"free": "3000\n7000"}, {"backend": "cpu"}):
            output = self.run_launcher(**kwargs)
            self.assertNotIn("--gpus", output)
            self.assertIn("--init -e VR_BACKEND=cpu", output)


if __name__ == "__main__":
    unittest.main()
