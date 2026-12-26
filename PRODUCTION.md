# CMS Phase-2 L1 Scouting data production

This repository produces the Monte Carlo ROOT ntuples used by SoftTauID
to reconstruct and evaluate ScoutPFTaus. The signal is a scalar resonance
decaying to a tau pair at 14 TeV. The eight mass points are `m20`, `m30`,
`m40`, `m50`, `m60`, `m70`, `m80` and `m90`, in GeV.

| Starting point | What to run |
| --- | --- |
| Existing signal LHE files | [Set up](#1-set-up-on-lxplus), [test](#3-test-before-submitting), [produce INFP](#4-produce-signal-inputs-with-htcondor), then [produce ntuples](#6-produce-performance-ntuples-with-htcondor) |
| Existing FastPUPPI inputs | [Set up](#1-set-up-on-lxplus), [check the inputs](#5-prepare-background-inputs), then [produce ntuples](#6-produce-performance-ntuples-with-htcondor) |
| Central CMS dataset | [Set up](#1-set-up-on-lxplus), [produce INFP with CRAB](#5-prepare-background-inputs), then [produce ntuples](#6-produce-performance-ntuples-with-htcondor) |
| Gridpack or input cards | [Generate LHE files](#8-generate-new-signal-lhe-files), then follow the signal workflow |

```text
Signal LHE ──► LHE ROOT ──► GEN-SIM ──► DIGI-RAW ──► INFP ──► perfNano.root
                 1             2            3          4           5
Central GEN-SIM-DIGI-RAW-MINIAOD ──────────────────────┘
```

Steps 1–4 run together in one HTCondor job for each signal event range.
Step 5 is a separate submission. **Wait for the first batch to finish
before creating the second.** The FP job list is fixed at creation time.

## 1. Set up on lxplus

Use a shell with CMS CVMFS, `cmssw-el8`, Git with sparse checkout support,
Python 3 with PyYAML, GitHub access and writable local scratch space.
For production you also need HTCondor access and valid credentials to read
the inputs and write your EOS destination. CRAB has additional requirements
listed in section 5.

```bash
git clone --branch feature/ci-validation https://github.com/valecamagni/submission.git
cd submission
git rev-parse HEAD
python3 tests/prepare_configs.py --list-samples
bash setup.sh
export CMSSW_BUILD="$(cat .cmssw-build)"
```

Run the remaining commands from this repository root unless a section says
otherwise. Record the printed Git revision with your production settings.
[setup.sh](setup.sh) starts EL8 if necessary, downloads the pinned software
and builds three SCRAM areas. It uses two build jobs by default. Set
`BUILD_JOBS` before running it to change that value.

The default build lives in node-local scratch. Keep the same node for
testing and `--create`. In a new shell on that node, reload `CMSSW_BUILD`
from `.cmssw-build`. If the directory has disappeared, rebuild. To choose
an explicit location, use an empty directory and keep the variable exported.

```bash
export CMSSW_BUILD="$(mktemp -d "${TMPDIR:-/tmp}/production-build.XXXXXXXX")"
bash setup.sh "$CMSSW_BUILD"
```

These are alternative setup methods. Only the no-argument form updates
`.cmssw-build`. An exported `CMSSW_BUILD` takes precedence over that file.

### Software and processing steps

| Step | Mode and configuration | Result |
| --- | --- | --- |
| 1 | `LHE` · [step0.py](configs/CMSSW_14_0_9/step0.py) | Convert LHE events to `out_step1.root` |
| 2 | `FEVTDEBUG` · [step1.py](configs/CMSSW_14_0_9/step1.py) | Showering, hadronization, decays and detector simulation in `out_step2.root` |
| 3 | `FEVTDEBUGHLT` · [step2.py](configs/CMSSW_14_0_9/step2.py) | Digitization, pileup, L1 and HLT emulation in `out_step3.root` |
| 4 | `INFP` · [runInputs151X.py](https://github.com/p2l1pfp/FastPUPPI/blob/ac37b69b3ece44d94505495f953ea7fbe71ef9f4/NtupleProducer/python/runInputs151X.py) | Retain inputs for L1 reconstruction in `inputs151X.root` |
| 5 | `FP` · [runPerformanceNTuple.py](https://github.com/valecamagni/FastPUPPI/blob/b0b8e1a3ed4f07878a4b6565c6d56385cdd84ff5/NtupleProducer/python/runPerformanceNTuple.py) | Rerun L1 reconstruction and write `perfNano.root` |

All areas use `el8_amd64_gcc12`. Steps 1–3 use `CMSSW_14_0_9`.
Steps 4 and 5 use separate builds of `CMSSW_15_1_0_pre4` because the EleMu
branch changes the `TkEm` and `PFTau` data formats.

| Area under `CMSSW_BUILD` | CMSSW source | FastPUPPI source |
| --- | --- | --- |
| `CMSSW_15_1_0_pre4` | [production-infp-el8 · dbac8ae](https://github.com/valecamagni/cmssw/commit/dbac8aee03b4f67886c6df26b4269e9b5c13758b) | [p2l1pfp · ac37b69](https://github.com/p2l1pfp/FastPUPPI/commit/ac37b69b3ece44d94505495f953ea7fbe71ef9f4) |
| `fp/CMSSW_15_1_0_pre4` | [production-fp-el8 · 56a829b](https://github.com/valecamagni/cmssw/commit/56a829b3fea2d1ca77883220d3dfe4869f973131) | [ele_mu · b0b8e1a](https://github.com/valecamagni/FastPUPPI/commit/b0b8e1a3ed4f07878a4b6565c6d56385cdd84ff5) |

The setup uses full commit IDs. Changing a mass point requires no branch
switch. After changing a release or revision, build in a fresh directory.

## 2. Choose inputs and output directories

The following example makes the defaults explicit. Replace the paths with
locations you can access. Use absolute paths and keep the same settings
for both submissions.

```bash
export LHE_BASE=/eos/cms/store/cmst3/group/l1tr/vcamagni/L1TauID/DATA/LHE
export INFP_OUTPUT="/eos/user/${USER:0:1}/$USER/cms-production/inputs"
export FP_OUTPUT="/eos/user/${USER:0:1}/$USER/cms-production/ntuples"
sample=m30
test -s "$LHE_BASE/$sample/$sample.lhe" && echo "LHE input found"
```

If the check prints nothing, verify the path and permissions before
continuing. The shared LHE directory contains one subdirectory per mass.
For example, the default `m30` input is `m30/m30.lhe`.

| YAML file | Input | Destination |
| --- | --- | --- |
| [submit_GENSIM_INFP_151X.yaml](submit_GENSIM_INFP_151X.yaml) | `LHE_BASE/<sample>/<sample>.lhe` | `INFP_OUTPUT/<sample>/4STEPS/151Xv0/` |
| [submit_INFP_151X.yaml](submit_INFP_151X.yaml) | Central dataset named by `input_dataset` | CRAB storage site and LFN under `/store/user/<username>/FPinputs` |
| [submit_FP_151X.yaml](submit_FP_151X.yaml) | The task's `input_directory` | `FP_OUTPUT/<sample>/FP/v151Xv0/` |

The version strings `151Xv0` and `v151Xv0` differ intentionally in the
examples because they match the two YAML files. Changing the first version
also requires updating the signal input paths in the FP YAML.

## 3. Test before submitting

```bash
SAMPLE="$sample" NEVENTS=5 NCPU=2 bash tests/test_pipeline.sh --dry-run
SAMPLE="$sample" NEVENTS=5 NCPU=2 bash tests/test_pipeline.sh
```

The first command prepares configurations. The second runs the five steps
locally and validates the ntuple. Neither queues jobs. The script prints
its working directory and final ROOT path. A small sample can lose all its
events to the generation filter. If that happens, inspect `step2.log` and
increase `NEVENTS`.

To test only step 5, point `FP_INPUT` at a compatible local or mounted
INFP ROOT file. Replace the example path before running the command.

```bash
SAMPLE=QCD_Pt20To30_PU200 FP_INPUT=/absolute/path/to/inputs151X.root \
    NEVENTS=5 bash tests/test_pipeline.sh
```

The test variables `SAMPLE`, `LHE`, `FP_INPUT`, `NEVENTS` and `NCPU` do
not select or resize batch jobs. Batch production uses `--task` and YAML
settings. Choose either `LHE` or `FP_INPUT` when overriding the input.

### Local test options

| Variable | Default | Purpose |
| --- | --- | --- |
| `SAMPLE` | `m20` | Task name in the FastPUPPI YAML |
| `FP_INPUT` | Unset | Absolute path to an INFP ROOT file for step 5 only |
| `NEVENTS` | 5 | Events to process |
| `NCPU` | 4 | Requested threads |
| `BUILD_JOBS` | 2 | Parallel SCRAM build jobs |
| `LHE` | First input for the selected sample in `submit_GENSIM_INFP_151X.yaml` | Absolute path to the LHE input |
| `CMSSW_BUILD` | Local build recorded by `bash setup.sh`, or a new temporary build | Directory containing a completed build |

### Output checks

See the [software and processing steps](#software-and-processing-steps)
for the pinned revisions and intermediate files. The test stops if the
generation filter leaves no events. The final check uses
[validate_output.py](tests/validate_output.py) and the generated
`required_branches.txt` in the working directory. It reads the first event
and checks the branches selected by the sample's tau producers.

### GitLab CI

[GitLab CI](.gitlab-ci.yml) checks the production YAML, Python and Bash on
pushes and merge requests. With an open merge request the MR pipeline
replaces the branch pipeline. Relevant changes and manual runs also build
CMSSW once and share the build with five parallel `edmConfigDump` jobs.
Each loads one configuration without processing events. Run the local
test above on lxplus to verify pileup access and ROOT output.

For a manual run, select `SAMPLE` (default `m30`). Set `FP_INPUT` to an
absolute INFP path for FastPUPPI only. The file need not exist on the runner.

## 4. Produce signal inputs with HTCondor

**The default signal settings create 4,000 jobs per mass point.** Each
task requests 1,000,000 input events, split into ranges of 250, with four
CPUs, 7,000 MB of memory and the `workday` flavour. Omitting `--task`
selects every task in `Common.tasks`. Repeat `--task` to select several.

### 4.1 Start with one small batch job

Use separate trial files and versions so that the trial cannot mix with
production files. This example prepares both YAML files for `m30`.

```bash
python3 - <<'PY'
from pathlib import Path
import yaml

def load(name):
    return yaml.safe_load(Path(name).read_text())

signal = load("submit_GENSIM_INFP_151X.yaml")
fp = load("submit_FP_151X.yaml")
signal["Common"].update(tasks=["m30"], version="trial01", ncpu=2)
signal["m30"].update(max_events=5, splitting_granularity=5)
fp["Common"].update(tasks=["m30"], version="trial01")
fp["m30"]["input_directory"] = "${INFP_OUTPUT}/m30/4STEPS/trial01"
for name, data in [("trial-inputs.yaml", signal), ("trial-fp.yaml", fp)]:
    with open(name, "x") as stream:
        yaml.safe_dump(data, stream, sort_keys=False)
PY
sample=m30
signal_yaml=trial-inputs.yaml
fp_yaml=trial-fp.yaml
```

The example creates new files and refuses to overwrite them. For a repeat
trial, choose fresh versions and filenames. For full production, use the
following assignments **instead** of the trial settings.

```bash
sample=m30
signal_yaml=submit_GENSIM_INFP_151X.yaml
fp_yaml=submit_FP_151X.yaml
```

### 4.2 Create and inspect

```bash
python3 submit.py -f "$signal_yaml" --task "$sample" --create
python3 submit.py -f "$signal_yaml" --task "$sample" --dry-run
```

Check the input, output path and job count. `--create` writes configurations,
the runtime archive and a Condor submit file. `--dry-run` calls
`condor_submit -dry-run` and writes `conf/condor.ads`. It does not process
events or test storage permissions. For `event_ranges`, use a positive
`max_events` divisible by `splitting_granularity`. The splitter drops an
incomplete final range.

### 4.3 Submit and monitor

Only run `--submit` when ready to queue the jobs. Keep the YAML, task
selection and working directory unchanged between commands.

```bash
python3 submit.py -f "$signal_yaml" --task "$sample" --submit
python3 submit.py -f "$signal_yaml" --task "$sample" --status
```

Inspect `gensim_infp/<version>/<sample>/logs/` for stdout, stderr and
the cluster event log. [The worker](templates/run_PRODUCTION.sh) receives
its configurations and sandbox through [HTCondor](templates/condorSubmit_PRODUCTION.sub).
It checks the event count after generation and before copying the output.
Keep the generated submission directories intact until all jobs finish.
Use a new version before changing a queued production.

The generated job files come from [submit.py](submit.py) and the
[templates](templates/). For a new task, add its name to `Common.tasks`
and define a top-level YAML block with the same name. For a new signal
mass, do this in both the signal and FP YAML files. Use `input_files` with
`event_ranges` for LHE input, `input_directory` with `file_based` for
existing ROOT files, or `input_dataset` with CRAB splitting for central
datasets. Keep `production_area: inputs` for INFP and
`production_area: ntuple` for FP.

For the trial, check the following directory after the job finishes.

```bash
ls -lh "$INFP_OUTPUT/m30/4STEPS/trial01/"
```

Expect `inputs151X_<cluster>_<process>.root`. For full production, compare
the successful job IDs with the files in the corresponding version directory.
Resolve failed jobs before creating the FP batch.

## 5. Prepare background inputs

### Reuse existing INFP files

[The FP YAML](submit_FP_151X.yaml) includes DY, minimum bias, nine QCD
transverse-momentum bins and top samples. Inspect the selected
`input_directory` before creating jobs. The script reads only ROOT files
directly inside that directory. For DY to tau pairs and minimum bias,
`BACKGROUND_BASE` overrides the shared base directory. Other background
tasks have individual paths.

If the required inputs already exist, select a task and proceed to section 6.

```bash
sample=QCD_Pt20To30_PU200
fp_yaml=submit_FP_151X.yaml
```

### Regenerate INFP from a central dataset with CRAB

[submit_INFP_151X.yaml](submit_INFP_151X.yaml) enables two extended DY
samples (`_NEW`) and dileptonic top production. It uses `FileBased`
splitting, one file per job, all events, four CPUs and 7,000 MB. The
commented minimum-bias example is inactive. Review the exact dataset,
`storage_site`, output location and version before creating a task.

**Pileup studies require an extra check.** The default signal INFP
configuration drops products outside its keep list. The FP tasks using
`addPileupInfo()` need `slimmedAddPileupInfo` and
`offlineSlimmedPrimaryVertices` to compute quantities such as
`Pileup_pthatmax`. The [EleMu input configuration](https://github.com/valecamagni/FastPUPPI/blob/b0b8e1a3ed4f07878a4b6565c6d56385cdd84ff5/NtupleProducer/python/runInputs151X.py)
keeps both when present in the source dataset. To use it, prepare a
dedicated YAML and configuration from the pinned checkout.

```bash
git -C "$CMSSW_BUILD/checkouts/ntuple" show HEAD:NtupleProducer/python/runInputs151X.py > runInputsWithPileup.py
grep -E 'slimmedAddPileupInfo|offlineSlimmedPrimaryVertices' runInputsWithPileup.py
sed 's|^ *cmssw_config: .*|      cmssw_config: runInputsWithPileup.py|' \
    submit_INFP_151X.yaml > background-infp.yaml
```

The sparse checkout may fetch that file from GitHub. Verify both keep
rules before continuing. Missing input products cannot be recovered by
adding a keep rule. If the source lacks them, choose another dataset or
remove `addPileupInfo();` from the corresponding FP task.

Use a CMS shell with CRAB available. Start from the repository root.
The following commands use the first extended DY dataset as an example.

```bash
cmssw-el8
repo=$PWD
export CMSSW_BUILD="${CMSSW_BUILD:-$(cat .cmssw-build)}"
source /cvmfs/cms.cern.ch/cmsset_default.sh
export SCRAM_ARCH=el8_amd64_gcc12
cd "$CMSSW_BUILD/CMSSW_15_1_0_pre4/src"
eval "$(scram runtime -sh)"
cd "$repo"
source /cvmfs/cms.cern.ch/crab3/crab.sh
voms-proxy-init --voms cms
dy=DYToTauTau_M-10To50_TuneCP5_14TeV-pythia8_NEW
python3 submit.py -f background-infp.yaml --task "$dy" --create
```

Review `fpinputs/151Xv0/<task>/conf/crab.py`, then submit
and monitor with CRAB.

```bash
python3 submit.py -f background-infp.yaml --task "$dy" --submit
crab status -d "fpinputs/151Xv0/$dy/crab_$dy"
exit
```

After completion, set the matching FP task's `input_directory` to the
actual directory containing the CRAB ROOT files. The FP task names for
DY omit `_NEW`. Check each numeric output directory separately if CRAB
created several. The HTCondor `--dry-run` and `--status` commands do not
monitor CRAB.

## 6. Produce performance ntuples with HTCondor

Use the `sample` and `fp_yaml` selected in section 4 or 5. Check
`inline_customize` for that task. The supplied configurations include PF
and PUPPI candidates, seeded-cone jets and constituents, neural-network
taus, generator taus and visible daughters, generator leptons, track-based
electromagnetic objects, standalone muons and vertices. Verify that the
input contains any additional products requested by the task.

```bash
python3 submit.py -f "$fp_yaml" --task "$sample" --create
python3 submit.py -f "$fp_yaml" --task "$sample" --dry-run
```

The default FP settings group 20 files per signal job and one file per
background job. Check the printed file count and job count before queuing.

```bash
python3 submit.py -f "$fp_yaml" --task "$sample" --submit
python3 submit.py -f "$fp_yaml" --task "$sample" --status
```

Logs are under `fp/<version>/<sample>/logs/`. The worker validates each
ntuple before copying it with `xrdcp` to EOS. The trial output is
`$FP_OUTPUT/m30/FP/trial01/perfNano_<cluster>_<process>.root`.

## 7. Validate and record the result

For the one-job trial, return to the repository root and run the following
in EL8. Keep the output path exported if you customized it.

```bash
cmssw-el8
repo=$PWD
build=${CMSSW_BUILD:-$(cat .cmssw-build)}
source /cvmfs/cms.cern.ch/cmsset_default.sh
export SCRAM_ARCH=el8_amd64_gcc12
cd "$build/fp/CMSSW_15_1_0_pre4/src"
eval "$(scram runtime -sh)"
cd "$repo"
python3 tests/validate_output.py "$FP_OUTPUT"/m30/FP/trial01/perfNano_*.root \
    fp/trial01/m30/conf/required_branches.txt
exit
```

Use a single explicit ROOT filename if the directory contains multiple
files. [The validator](tests/validate_output.py) checks the `Events` tree,
reads the first entry and verifies the branches required by the configured
tau producers. With the default tau settings it checks `nGenTaus`,
`nGenVisTaus` and `L1nnPuppiTaus_pfIdx0` through `pfIdx15`. Also compare
the number of outputs with the successful jobs. Record the Git revision,
YAML files, input datasets, cluster IDs and output directories with the
analysis. The ntuples are the inputs to SoftTauID clustering and preprocessing.

## 8. Generate new signal LHE files

This optional upstream procedure follows the original ScoutPFTau
production notes. Skip it when the LHE files already exist. Gridpack
generation uses its own software environment, independent of the EL8
reconstruction setup. Work in a dedicated scratch directory.

### 8.1 Use an existing 14 TeV gridpack

The original Phase-2 gridpacks were stored under
`/eos/cms/store/cmst3/group/l1tr/vcamagni/L1TauID/DATA/gridpacks_Xtautau_Phase2/`.
Set `gridpack` to the absolute path of the selected archive. This example
uses the 20 GeV mass point, 1,000,000 events, seed 12345 and four threads.
Use distinct seeds for independent runs. Run large generation jobs on
appropriate batch resources.

```bash
gridpack=/absolute/path/to/ggHTauTau-M-20_el9_amd64_gcc11_CMSSW_13_2_9_tarball.tar.xz
mkdir -p m20-generation
cd m20-generation
tar -xf "$gridpack"
# If the archive contains a top-level directory, enter it first.
./runcmsgrid.sh 1000000 12345 4
test -s cmsgrid_final.lhe
```

Copy the result to a **new writable** LHE base, then export that base in
the submission shell. Do not overwrite the shared input sample.

```bash
export LHE_BASE="/eos/user/${USER:0:1}/$USER/cms-production/LHE"
mkdir -p "$LHE_BASE/m20"
cp -n cmsgrid_final.lhe "$LHE_BASE/m20/m20.lhe"
```

Repeat for each mass. Match the requested event count to the available
events and the splitting granularity.

### 8.2 Rebuild a 14 TeV gridpack from Run 3 cards

The historical starting point was a 13.6 TeV Run 3 gridpack. Use its
input cards and set both proton beams to 7,000 GeV. The original notes
do not identify a pinned `genproductions` revision. Record the revision
and actual output filename when rebuilding.

```bash
base=/cvmfs/cms.cern.ch/phys_generator/gridpacks/RunIII/13p6TeV/slc7_amd64_gcc10/MadGraph5_aMCatNLO/GluGluPhiTauMuTauH
name=ggHTauTau-M-20_slc7_amd64_gcc10_CMSSW_12_4_11_patch3
tar -xf "$base/${name}_tarball.tar.xz"
cards="$PWD/$name/InputCards"
test -f "$cards/run_card.dat"
git clone https://github.com/cms-sw/genproductions.git
cd genproductions/bin/MadGraph5_aMCatNLO
dest=cards/ggHTauTau-M-20
mkdir -p "$dest/InputCards"
cp -r "$cards/." "$dest/InputCards/"
```

Edit `cards/ggHTauTau-M-20/InputCards/run_card.dat` in the new copy.
Keep the other settings unchanged for the reference sample.

```text
7000 = ebeam1
7000 = ebeam2
```

```bash
git rev-parse HEAD
./gridpack_generation.sh ggHTauTau-M-20 cards/ggHTauTau-M-20
```

Use the resulting archive in section 8.1. Confirm the directory layout
when working with a different gridpack or generation release.

## 9. Physics settings and historical production

The checked-in simulation configurations follow Phase2Spring24. The
reference requests are [PPD-Phase2Spring24pLHEGS-00002](https://cms-pdmv-prod.web.cern.ch/mcm/public/restapi/requests/get_setup/PPD-Phase2Spring24pLHEGS-00002)
and [TSG-Phase2Spring24DIGIRECOMiniAOD-00122](https://cms-pdmv-prod.web.cern.ch/mcm/public/restapi/requests/get_setup/TSG-Phase2Spring24DIGIRECOMiniAOD-00122).

| Setting | Value |
| --- | --- |
| Era and geometry | `Phase2C17I13M9`, `Extended2026D110` |
| Global tag | `140X_mcRun4_realistic_v4` |
| Beam spot and energy | `HLLHC14TeV`, 14 TeV centre of mass |
| Hadronization | `Pythia8ConcurrentHadronizerFilter`, CP5 |
| Jet matching | `qCut = 20 GeV`, `nJetMax = 2` |
| Pileup | `AVE_200_BX_25ns`, mean 200 interactions, 25 ns spacing |
| HLT menu | `@relval2026` |

The minimum-bias dataset used for mixing is
`/MinBias_TuneCP5_14TeV-pythia8/Phase2Spring24GS-140X_mcRun4_realistic_v4-v1/GEN-SIM`.

The [original 140X production](140XProd_documentation.md) used
`CMSSW_14_2_0_pre2` and `runInputs140X.py` for step 4. Its
[archived YAML](old_yaml/submit_GENSIM_INFP_140X.yaml) and historical
`142Xv0` inputs are separate from the current 151X workflow. The original
analysis ntuples were stored under `/eos/home-v/vcamagni/SoftTauTrigger/FP_all/`.
The current scripts do not write there by default.
