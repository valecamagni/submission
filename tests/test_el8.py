import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import submit


class RuntimeTest(unittest.TestCase):
    def test_worker_glibc(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sandbox.tgz"
            with tarfile.open(path, "w:gz") as archive:
                for name in ["lib/el8_amd64_gcc12/good.so", "lib/el8_amd64_gcc12/bad.so.1", "src/example.py"]:
                    item = tarfile.TarInfo(name)
                    item.size = 1
                    archive.addfile(item, io.BytesIO(b"x"))
            with patch("submit.subprocess.run") as readelf:
                readelf.return_value.returncode = 0
                readelf.return_value.stdout = "Name: GLIBC_2.28  Flags: none"
                submit.check_el8_sandbox(path)
                self.assertEqual(readelf.call_count, 2)
                readelf.return_value.stdout += "\nName: GLIBC_2.32  Flags: none"
                with self.assertRaisesRegex(SystemExit, r"bad.so.1 .*GLIBC_2.32"):
                    submit.check_el8_sandbox(path)

    def test_failed_build_keeps_previous_sandbox(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "sandbox.tgz"
            target.write_bytes(b"original")
            with patch("submit.add_development_runtime"), patch(
                    "submit.check_el8_sandbox", side_effect=SystemExit("incompatible")):
                with self.assertRaises(SystemExit):
                    submit.production_sandbox(Path(folder), target, True)
            self.assertEqual(target.read_bytes(), b"original")
            self.assertEqual(list(Path(folder).iterdir()), [target])


if __name__ == "__main__":
    unittest.main()
