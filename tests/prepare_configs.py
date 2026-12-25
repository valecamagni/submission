
import argparse
import os
import shutil
import sys
from pathlib import Path

# Locate the submission repository
REPO_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_DIR))

from submit import createJobConfig, parse_yaml


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("--workdir", required=True)
    parser.add_argument("--cmssw151", required=True)
    parser.add_argument("--fp-area", help="Separate CMSSW area for the performance ntuple")
    parser.add_argument("--lhe", required=True)
    parser.add_argument("--nevents", type=int, default=5)
    parser.add_argument("--ncpu", type=int, default=4)

    args = parser.parse_args()

    workdir = Path(args.workdir).resolve()
    cmssw151 = Path(args.cmssw151).resolve()
    lhe_file = Path(args.lhe).resolve()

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

    # Parameters for a single test job
    params = {
        "NJOBS": 1,
        "INFILES": [[f"file:{lhe_file}"]],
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

    # Read the m20 customizations from the production YAML
    fp_yaml = parse_yaml(
        REPO_DIR / "submit_FP_151X.yaml"
    )

    customizations = fp_yaml["m20"]["inline_customize"]

    fp_area = Path(args.fp_area).resolve() if args.fp_area else cmssw151
    shutil.copy(
        fp_area / "src/FastPUPPI/NtupleProducer/python/runPerformanceNTuple.py",
        workdir / "input_cfg.py"
    )

    fp_params = {
        **params,
        "INFILES": [["file:inputs151X.root"]],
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
