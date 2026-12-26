"""Private HTCondor history. Only encrypted data is copied to WebEOS."""
import base64
import collections
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
STORE = Path.home() / "private" / "fastpuppi-monitor"
KEY = STORE / "key"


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


def refresh(row):
    log = Path(row["folder"]) / "logs" / ('condor.%s.log' % row["cluster"])
    row["log"] = str(log)
    states = {}
    if log.is_file():
        with log.open(errors="replace") as stream:
            for line in stream:
                match = re.match(r"^(\d{3}) \((\d+)\.(\d+)\.\d+\)", line)
                if not match or int(match[2]) != row["cluster"]:
                    continue
                code, proc = match[1], int(match[3])
                if code == "005":
                    result = next(stream, "")
                    states[proc] = "Done" if "Normal termination (return value 0)" in result else "Failed"
                elif code in STATES:
                    states[proc] = STATES[code]
    counts = collections.Counter(states.values())
    if len(states) < row["jobs"]:
        counts["Unknown"] = row["jobs"] - len(states)
    if counts["Done"] and row["jobs"] <= 20:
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
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    site = Path((STORE / "site").read_text().strip())
    rows = []
    for path in STORE.glob("[0-9]*.json"):
        row = json.loads(path.read_text())
        if not row.get("finished"):
            refresh(row)
            if all(k in ("Failed","Removed","Done") for k in row["counts"]):
                row["finished"] = now()
                atomic(path, json.dumps(row).encode())
        rows.append(row)
    rows.sort(key=lambda r:r["submitted"], reverse=True)
    payload = json.dumps(dict(updated=now(), rows=rows)).encode()
    nonce = os.urandom(12)
    cipher = AESGCM(base64.b64decode(KEY.read_text().strip()))
    sealed = base64.b64encode(nonce + cipher.encrypt(nonce, payload, None))
    page = (ROOT / "monitor/index.html").read_bytes().replace(b"__HISTORY__", sealed)
    atomic(STORE / "index.html", page)
    atomic(site / "index.html", page, web=True)
    print(now(), len(rows), "submissions")


if __name__ == "__main__":
    publish()
