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
    def test_owner_only_publication(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(monitor, "STORE", Path(tmp)), patch.object(
                monitor, "SITE", Path(tmp) / "site"):
            site = Path(tmp) / "public"
            site.mkdir()
            monitor.SITE.write_text(str(site))
            rules = site / ".htaccess"
            rules.write_text("Require valid-user\n")
            with self.assertRaises(SystemExit):
                monitor.publish()
            self.assertFalse((site / "index.html").exists())
            owner = monitor.pwd.getpwuid(monitor.os.getuid()).pw_name
            rules.write_text("DirectoryIndex index.html\nAuthType openid-connect\n"
                             f"Require claim preferred_username:{owner}\n")
            (Path(tmp) / "123.json").write_text(json.dumps(dict(
                submitted="2026-01-01", finished=True, sample="</script><script>")))
            monitor.publish()
            page = (site / "index.html").read_text()
            self.assertNotIn("Unlock submission history", page)
            data = page.split('type="application/json">')[1].split("</script>")[0]
            self.assertEqual(json.loads(data)["rows"][0]["sample"], "</script><script>")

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

    def test_step_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            row = dict(stage="4STEPS", cluster=123)
            out = folder / "job.123.0.out"
            out.write_text("Running job_config_step2_0.py\n")
            job = monitor.step_progress(row, 0, "Running", folder)
            self.assertEqual((job["complete"], job["active"]), (1, 1))
            out.write_text("Running job_config_step4_0.py\n")
            (folder / "job.123.0.err").write_text("----- Begin Fatal Exception\nException Message:\nfailed to load plugin\n----- End Fatal Exception")
            job = monitor.step_progress(row, 0, "Failed", folder)
            self.assertEqual((job["complete"], job["active"]), (3, 3))
            self.assertEqual(job["error"], "failed to load plugin")
            self.assertEqual(monitor.step_progress(row, 0, "Idle", folder)["complete"], 0)
            row["stage"] = "FP"
            out.write_text("Running job_config_0.py\nProcessing complete\nSaving /eos/test\n")
            self.assertTrue(monitor.step_progress(row, 0, "Running", folder)["transfer"])
            self.assertEqual(monitor.step_progress(row, 0, "Done", folder)["complete"], 1)

    def test_running_job_without_transferred_output(self):
        with tempfile.TemporaryDirectory() as tmp, patch("production_monitor.subprocess.run") as run:
            row = dict(stage="4STEPS", cluster=123)
            run.return_value = SimpleNamespace(returncode=0, stdout="Running job_config_step3_0.py\n")
            job = monitor.step_progress(row, 0, "Running", Path(tmp))
            self.assertEqual((job["complete"], job["active"]), (2, 2))
            self.assertEqual(run.call_args[0][0], ["condor_tail", "-maxbytes", "65536", "123.0"])
            run.side_effect = OSError()
            self.assertIsNone(monitor.step_progress(row, 0, "Running", Path(tmp))["active"])
            monitor.step_progress(row, 0, "Failed", Path(tmp))
            self.assertEqual(run.call_count, 2)

    def test_last_observed_stage_is_reset_on_retry(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(monitor, "running_tail") as tail:
            (Path(tmp) / "logs").mkdir()
            log = Path(tmp) / "logs/condor.123.log"
            log.write_text("001 (123.000.000) start\n")
            row = dict(cluster=123, jobs=1, stage="4STEPS", folder=tmp)
            tail.return_value = "Running job_config_step3_0.py"
            monitor.refresh(row)
            tail.return_value = ""
            cached = monitor.refresh(row)["steps"][0]
            self.assertTrue(cached["stale"])
            self.assertEqual(cached["complete"], 2)
            with log.open("a") as stream:
                stream.write("004 (123.000.000) evicted\n001 (123.000.000) retry\n")
            self.assertEqual(monitor.refresh(row)["steps"][0]["complete"], 0)

    def test_production_template_does_not_request_streaming(self):
        template = (submit.REPO / "templates/condorSubmit_PRODUCTION.sub").read_text()
        self.assertNotRegex(template.lower(), r"(?m)^\s*stream_(output|error)\s*=")

    def test_only_real_submission_is_registered(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(monitor, "STORE", Path(tmp)), patch.object(
                monitor, "SITE", Path(tmp)/"site"), patch("submit.subprocess.run") as run:
            monitor.SITE.touch()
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
