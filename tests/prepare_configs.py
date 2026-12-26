
import argparse
import os
import shutil
import sys
from pathlib import Path

# Locate the submission repository
REPO_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_DIR))

import yaml


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("--list-samples", action="store_true")
    parser.add_argument("--sample", default="m20")
    parser.add_argument("--workdir")
    parser.add_argument("--cmssw151")
    parser.add_argument("--fp-area", help="Separate CMSSW area for the performance ntuple")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--lhe", help="Override the sample's LHE input")
    inputs.add_argument("--fp-input", help="Run only step 5 on an existing INFP file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--nevents", type=int, default=5)
    parser.add_argument("--ncpu", type=int, default=4)
    args = parser.parse_args()

    with (REPO_DIR / "submit_GENSIM_INFP_151X.yaml").open() as stream:
        generation = yaml.safe_load(stream)
    with (REPO_DIR / "submit_FP_151X.yaml").open() as stream:
        fp = yaml.safe_load(stream)
    samples = fp["Common"]["tasks"]
    if args.list_samples:
        for name in samples:
            mode = "LHE or INFP" if generation.get(name, {}).get("input_files") else "INFP"
            print(f"{name}  [{mode}]")
        return
    if args.sample not in samples or args.sample not in fp:
        parser.error(f"Unknown sample {args.sample!r}. Use --list-samples for available names.")
    if not args.workdir or not args.cmssw151:
        parser.error("--workdir and --cmssw151 are required to generate configurations")

    files = generation.get(args.sample, {}).get("input_files", [])
    if not args.fp_input and not files:
        parser.error(f"{args.sample} has no generation configuration. Set FP_INPUT to an INFP ROOT file.")
    raw = args.fp_input or args.lhe or files[0]
    path = Path(raw[5:] if raw.startswith("file:") else raw)
    if not path.is_absolute() or any(c in str(path) for c in ("'", "\\", "\n", "\r")):
        parser.error("Use an absolute input path without quotes, backslashes or line breaks")
    if not args.dry_run and not (path.is_file() and os.access(path, os.R_OK) and path.stat().st_size):
        parser.error(f"Missing, empty or unreadable input: {path}")
    print(f"Input for {args.sample}: {path}")
    customizations = fp[args.sample]["inline_customize"]
    from submit import createJobConfig

    workdir = Path(args.workdir).resolve()
    cmssw151 = Path(args.cmssw151).resolve()
    workdir.mkdir(parents=True, exist_ok=True)

    # createJobConfig uses relative template paths
    os.chdir(REPO_DIR)

    # FastPUPPI configurations
    fastpuppi = (
        cmssw151 / "src/FastPUPPI/NtupleProducer/python"
    )

    # Use the 14X configurations from this checkout.
    configs140 = REPO_DIR / "configs" / "CMSSW_14_0_9"
    configs = [
        ("LHE", configs140 / "step0.py"),
        ("FEVTDEBUG", configs140 / "step1.py"),
        ("FEVTDEBUGHLT", configs140 / "step2.py"),
        ("INFP", fastpuppi / "runInputs151X.py"),
    ]

    if args.fp_input:
        configs = []

    # Parameters for a single test job
    params = {
        "NJOBS": 1,
        "INFILES": [[f"file:{path}"]],
        "PUFILES": [],
        "SEEDS": [1],
        "SPLIT": [0],
        "TEMPL_NEVENTS": args.nevents,
        "TEMPL_NCPU": args.ncpu,
        "TEMPL_SPLITTINGMODE": "event_ranges",
        "TEMPL_TASKCONFDIR": str(workdir),
        "TEMPL_OUTFILE": "inputs151X.root",
    }

    # Generate the four production steps
    previous_output = None

    for idx, (mode, config) in enumerate(configs, start=1):

        step = f"step{idx}"

        shutil.copy(
            config,
            workdir / f"input_{step}_cfg.py"
        )

        output = (
            f"out_{step}.root"
            if idx < len(configs)
            else "inputs151X.root"
        )

        createJobConfig(
            mode=mode,
            params=params,
            step_name=step,
            in_file=previous_output,
            out_file=output,
        )

        previous_output = f"file:{output}"

        print(f"Prepared {step}: {mode}")

    # Match the output checks to the producers enabled for this sample.
    producers = {line.split("(", 1)[0].strip() for line in customizations}
    required = []
    if "addGenTaus" in producers:
        required.append("nGenTaus")
    if "addGenVisTaus" in producers:
        required.append("nGenVisTaus")
    if "addNNPuppiTaus_v2" in producers:
        required.extend(f"L1nnPuppiTaus_pfIdx{i}" for i in range(16))
    (workdir / "required_branches.txt").write_text("\n".join(required))

    fp_area = Path(args.fp_area).resolve() if args.fp_area else cmssw151
    shutil.copy(
        fp_area / "src/FastPUPPI/NtupleProducer/python/runPerformanceNTuple.py",
        workdir / "input_cfg.py"
    )

    fp_params = {
        **params,
        "INFILES": [[f"file:{path}" if args.fp_input else "file:inputs151X.root"]],
        "TEMPL_SPLITTINGMODE": "file_based",
        "TEMPL_OUTFILE": "perfNano.root",
        "TEMPL_CUSTOMIZE": "\n".join(customizations),
    }

    createJobConfig(
        mode="FP",
        params=fp_params,
        out_file="perfNano.root",
    )

    print("Prepared performance ntuple configuration")
    print(f"All configurations stored in: {workdir}")


if __name__ == "__main__":
    main()
