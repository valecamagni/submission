import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import production_monitor as monitor
import submit


class MonitorTest(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "logs").mkdir()
            log = root / "logs/condor.123.log"
            row = dict(folder=tmp, cluster=123, jobs=2)
            self.assertEqual(monitor.refresh(row)["counts"], {"Unknown": 2})
            log.write_text("000 (123.000.000) x\n001 (123.000.000) x\n012 (123.001.000) x\n")
            self.assertEqual(monitor.refresh(row)["counts"], {"Running": 1, "Held": 1})
            with log.open("a") as stream:
                stream.write("005 (123.000.000) x\n (1) Normal termination (return value 0)\n"
                             "013 (123.001.000) x\n005 (123.001.000) x\n (1) Normal termination (return value 1)\n")
            self.assertEqual(monitor.refresh(row)["counts"], {"Done": 1, "Failed": 1})

    def test_only_real_submission_is_registered(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(monitor, "STORE", Path(tmp)), patch.object(
                monitor, "KEY", Path(tmp)/"key"), patch("submit.subprocess.run") as run:
            monitor.KEY.touch()
            conf = Path(tmp)/"conf"
            conf.mkdir()
            (conf/"monitor.json").write_text('{"events":100}')
            task = SimpleNamespace(task_dir=tmp, crab=False, production_area="inputs",
                                   task_name="m50", version="v1")
            submit.submitTask("gensim_infp", task, True)
            self.assertFalse(list(Path(tmp).glob("*.json")))
            run.return_value.stdout = "123.0 - 123.0\n"
            submit.submitTask("gensim_infp", task)
            row = json.loads((Path(tmp)/"123.json").read_text())
            self.assertEqual(row["batch"], "m50_gensim_infp_v1")
            self.assertEqual(row["events"], 100)


if __name__ == "__main__":
    unittest.main()
