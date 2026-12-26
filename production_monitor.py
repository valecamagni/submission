"""Private HTCondor history. Publish only to the owner-restricted WebEOS directory."""
import os
import sys

# cmsenv can load CMSSW's libpython before the first extension import.
# Restart the CLI only, leaving submit.py and its parent shell untouched.
if __name__ == "__main__" and any(os.environ.get(k) for k in ("LD_LIBRARY_PATH", "LD_PRELOAD")):
    clean = os.environ.copy()
    clean.pop("LD_LIBRARY_PATH", None)
    clean.pop("LD_PRELOAD", None)
    os.execve("/usr/bin/python3", ["/usr/bin/python3", "-I", *sys.argv], clean)

import pwd
import collections
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
STORE = Path.home() / "private" / "fastpuppi-monitor"
SITE = STORE / "site"


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def atomic(path, data, web=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
    if web:
        os.chmod(stream.name, 0o644)
    os.replace(stream.name, path)


def snapshot(task, cfg, recovered=False):
    conf = Path(task.task_dir).resolve() / "conf"
    common = cfg["Common"]
    job = (conf / "condorSubmit.sub").read_text()
    count = int(re.search(r"(?im)^queue\s+(\d+)", job)[1])
    task_cfg = cfg[task.task_name]
    record = dict(sample=task.task_name, stage=common["mode"], version=task.version,
                  jobs=count, folder=str(conf.parent), recovered=recovered,
                  output=next(x[7:] for x in (conf / "params.sh").read_text().splitlines()
                              if x.startswith("OUTDIR=")),
                  events=task_cfg.get("splitting_granularity", 0)*count
                  if task_cfg.get("splitting_mode") == "event_ranges" else None,
                  settings=task_cfg, area=str(common.get("runtime_path", "")),
                  configs=cfg["Configuration"], resources=job.split("should_transfer_files")[0],
                  hashes={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in conf.glob("input*cfg.py")})
    branches = conf / "required_branches.txt"
    if branches.is_file() and common["mode"] == "FP":
        record["branches"] = branches.read_text().splitlines()
    if not recovered:
        record["prepared"] = now()
        for field, args in [("commit", ["rev-parse", "HEAD"]),
                            ("changes", ["status", "--short", "--untracked-files=no"])]:
            record[field] = subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                                           text=True).stdout.strip()
    atomic(conf / "monitor.json", json.dumps(record, default=str).encode())


def register(task, cluster, batch, submitted=None):
    conf = Path(task.task_dir).resolve() / "conf"
    entry = json.loads((conf / "monitor.json").read_text())
    entry.update(cluster=int(cluster), batch=batch, submitted=submitted or now())
    with (STORE / f"{cluster}.json").open("x") as stream:
        json.dump(entry, stream)


STEP_LIMIT = 20


def log_tail(path):
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 65536))
            return stream.read().decode(errors="replace")
    except FileNotFoundError:
        return ""


def running_tail(cluster, proc):
    """Take a bounded snapshot, without opening a persistent output stream."""
    try:
        result = subprocess.run(
            ["condor_tail", "-maxbytes", "65536", f"{int(cluster)}.{int(proc)}"],
            capture_output=True, text=True, errors="replace", timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def step_progress(row, proc, state, directory):
    """Use only confirmed transitions. A completed cmsRun need not imply EOS success."""
    prefix = directory / f"job.{row['cluster']}.{proc}"
    names = ["FastPUPPI"] if row["stage"] == "FP" else ["LHE", "GEN-SIM", "DIGI-RAW", "FPinputs"]
    progress = dict(proc=proc, state=state, names=names, complete=0, active=None)
    if state == "Done":
        progress["complete"] = len(names)
        return progress
    if state not in ("Running", "Failed", "Held", "Suspended"):
        return progress
    output = log_tail(Path(f"{prefix}.out"))
    if state == "Running" and not output.strip():
        output = running_tail(row["cluster"], proc)
    for line in output.splitlines():
        start = re.match(r"^(?:Running|Starting final configuration:) job_config(?:_step([1-4]))?_\d+\.py", line)
        if start:
            index = int(start[1] or 1) - 1
            progress.update(complete=index, active=index)
        elif line.startswith("Step complete: ") and line[-1:] in ("1", "2", "3"):
            progress.update(complete=int(line[-1]), active=None)
        elif line == "Processing complete" or line.startswith("Saving "):
            progress.update(complete=len(names), active=None, transfer=True)
    if state == "Failed":
        tail = log_tail(Path(f"{prefix}.err"))
        if "Begin Fatal Exception" in tail:
            message = tail.rsplit("Begin Fatal Exception", 1)[1].split("----- End Fatal Exception")[0]
            progress["error"] = message.partition("Exception Message:")[2].strip()[:600] or message.strip()[-600:]
    return progress


def event_states(log, cluster, attempts=None):
    states = {}
    if log.is_file():
        with log.open(errors="replace") as stream:
            for line in stream:
                match = re.match(r"^(\d{3}) \((\d+)\.(\d+)\.\d+\)", line)
                if not match or int(match[2]) != cluster:
                    continue
                code, proc = match[1], int(match[3])
                if code == "001" and attempts is not None:
                    attempts[proc] += 1
                if code == "005":
                    result = next(stream, "")
                    if not result.strip():
                        continue
                    states[proc] = "Done" if "Normal termination (return value 0)" in result else "Failed"
                elif code in STATES:
                    states[proc] = STATES[code]
    return states


def refresh(row):
    log = Path(row["folder"]) / "logs" / ('condor.%s.log' % row["cluster"])
    row["log"] = str(log)
    attempts = collections.Counter()
    states = event_states(log, row["cluster"], attempts)
    counts = collections.Counter(states.values())
    if len(states) < row["jobs"]:
        counts["Unknown"] = row["jobs"] - len(states)
    if row["jobs"] <= STEP_LIMIT and row.get("stage") in ("4STEPS", "FP"):
        previous = {job["proc"]: job for job in row.get("steps", [])}
        row["steps"] = []
        for proc in range(row["jobs"]):
            state = states.get(proc, "Unknown")
            job = step_progress(row, proc, state, log.parent)
            job["attempt"] = attempts[proc]
            old = previous.get(proc, {})
            # A bounded tail can miss the marker during a long cmsRun step.
            if (state == "Running" and job["active"] is None and not job["complete"]
                    and old.get("state") == "Running" and old.get("attempt") == attempts[proc]
                    and (old.get("active") is not None or old.get("complete"))):
                job = dict(old, stale=True)
            row["steps"].append(job)
    if counts["Done"] and row["jobs"] <= STEP_LIMIT:
        results = []
        for proc, state in states.items():
            if state != "Done":
                continue
            output = log.parent / f"job.{row['cluster']}.{proc}.out"
            if output.is_file():
                with output.open("rb") as stream:
                    stream.seek(max(0, output.stat().st_size - 16384))
                    tail = stream.read().decode(errors="replace")
                lines = re.findall(r"^(?:Found \d+ events in inputs151X.root|Validated perfNano.root .*|Saving /.*)$", tail, re.M)
                results.extend(lines[-2:])
        row["results"] = results
    row["counts"] = dict(counts)
    row["status"] = next(s for s in PRIORITY if counts[s])
    return row


STATES = {"000":"Idle", "001":"Running", "004":"Idle", "007":"Idle",
          "009":"Removed", "010":"Suspended", "011":"Running", "012":"Held", "013":"Idle"}
PRIORITY = ("Failed","Held","Suspended","Running","Idle","Unknown","Removed","Done")


def publish():
    site = Path(SITE.read_text().strip())
    owner = pwd.getpwuid(os.getuid()).pw_name
    directives = (site / ".htaccess").read_text().splitlines()
    rules = [line.strip() for line in directives if line.strip() and not line.lstrip().startswith("#")]
    if rules != ["DirectoryIndex index.html", "AuthType openid-connect",
                 f"Require claim preferred_username:{owner}"]:
        raise SystemExit("WebEOS access rules differ from the verified owner-only configuration")
    rows = []
    for path in STORE.glob("[0-9]*.json"):
        row = json.loads(path.read_text())
        if not row.get("finished"):
            previous = row.get("steps")
            refresh(row)
            if all(k in ("Failed","Removed","Done") for k in row["counts"]):
                row["finished"] = now()
            if row.get("finished") or previous != row.get("steps"):
                atomic(path, json.dumps(row).encode())
        rows.append(row)
    rows.sort(key=lambda r:r["submitted"], reverse=True)
    payload = json.dumps(dict(updated=now(), rows=rows)).encode()
    # Escape HTML delimiters even inside a non-executable JSON script element.
    safe = payload.replace(b"<", b"\\u003c")
    page = (ROOT / "monitor/index.html").read_bytes().replace(b"__HISTORY__", safe)
    atomic(STORE / "index.html", page)
    atomic(site / "index.html", page, web=True)
    print(now(), len(rows), "submissions")
    for row in rows:
        for job in row.get("steps", []):
            names, n, i = job["names"], job["complete"], job["active"]
            label = names[i] if i is not None else ("EOS transfer" if job.get("transfer") else "")
            if job.get("stale"):
                label = f"(last observed {label or 'between steps'})"
            print(f"{row['cluster']}.{job['proc']} {row['sample']} {job['state']} {label} "
                  f"[{'#'*n}{'-'*(len(names)-n)}] {n}/{len(names)} steps complete")
    return any(not row.get("finished") for row in rows)


if __name__ == "__main__":
    import argparse
    import time
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", action="store_true", help="Refresh every minute while jobs are pending")
    args = parser.parse_args()
    try:
        while publish() and args.watch:
            time.sleep(60)
    except KeyboardInterrupt:
        pass
