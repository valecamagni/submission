"""Check the production tasks without opening their input files."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from submit import parse_yaml


def check(path, modes, fields):
    config = parse_yaml(path)
    common = config["Common"]
    tasks = common["tasks"]
    if not tasks or len(set(tasks)) != len(tasks):
        raise ValueError(f"{path}: empty or duplicate task list")
    if [step["mode"] for step in config["Configuration"]] != modes:
        raise ValueError(f"{path}: expected steps {modes}")
    for step in config["Configuration"]:
        source = step["cmssw_config"]
        if not source.startswith("${AREA}/") and not Path(source).is_file():
            raise ValueError(f"{path}: missing {source}")
    for name in tasks:
        task = config[name]
        for key in fields + ["splitting_mode", "max_events", "job_flavor"]:
            if not task.get(key):
                raise ValueError(f"{path}: {name} missing {key}")
        if task["splitting_granularity"] < 1:
            raise ValueError(f"{path}: invalid splitting for {name}")
    print(f"{path}: {len(tasks)} tasks")
    return set(tasks)


signal = check("submit_GENSIM_INFP_151X.yaml", ["LHE", "FEVTDEBUG", "FEVTDEBUGHLT", "INFP"], ["input_files"])
fp = check("submit_FP_151X.yaml", ["FP"], ["input_directory", "inline_customize"])
if signal - fp:
    raise ValueError(f"Missing FastPUPPI tasks: {sorted(signal - fp)}")
