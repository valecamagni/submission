# CMS Phase-2 FastPUPPI ntuples

[Setup](#setup-on-lxplus) · [100-event test](#100-event-m50-example) · [Submission](#submit-production-jobs) · [ROOT output](#output-files) · [Monitor](#private-production-monitor)

## Project overview

This repository produces ROOT ntuples for studying the performance of the
CMS Phase-2 Level-1 trigger on simulated events. The ntuples combine Level-1 objects,
particle-flow candidates and generator information for comparisons of tau
reconstruction in signal and background samples under pileup conditions.

The workflow separates detector simulation from FastPUPPI ntuple production.
Once the intermediate ROOT files (FPinputs) are available, you can change
which objects to save and rerun FastPUPPI without repeating the simulation.

## Key features

- Select a sample and configure input paths, job splitting and output locations in YAML.
- Test a few events locally on lxplus before scaling up with HTCondor.
- Check the final ROOT tree for required branches.

## Workflow architecture

```mermaid
flowchart TD
    A["A · LHE files"] --> S["Stage 1 · Simulation and FPinput production"]
    S --> I["FPinputs on EOS"]
    B["B · Existing FPinputs"] --> F["Stage 2 · FastPUPPI"]
    I --> F
    F --> O["ROOT ntuples on EOS"]
```

For HTCondor, each stage requires a separate submission. On path A, check
the FPinputs before submitting stage 2. Path B starts directly at stage 2.

## Extensions to the original repository

Compared with the `4STEPS` branch at `6d2dbdd`, this branch adds

- a reproducible EL8 setup with pinned CMSSW package and FastPUPPI revisions,
- GitLab CI configuration checks and local tests with real input files,
- a shared [FastPUPPI configuration](#fastpuppi-settings) for 24 samples,
- EL8 library compatibility checks for HTCondor jobs, and
- an optional [private monitor](#private-production-monitor) that records
  submissions and shows the last observed processing step.

## Production workflow

| Where | What happens |
| --- | --- |
| GitLab CI | Checks code on push. Relevant merge requests and manual runs also build CMSSW and load configurations without processing events. |
| lxplus | Run a recommended test on five real events before submitting jobs. |
| HTCondor | Process the full sample in parallel. |
| EOS | Find the final ROOT ntuples. |

Choose [option A](#a-start-from-lhe-files) for LHE files or
[option B](#b-select-existing-fpinputs) for existing FPinputs.

### GitLab CI

A branch push runs the YAML, Python (including unit tests) and shell checks.
Include `[full-ci]` in the commit title to opt into the full build and configuration
checks on that push. To run them without a commit, select **Build → Pipelines →
New pipeline** in GitLab, select your branch and set the variables below. An open merge request
uses the merge request pipeline instead of running duplicate branch checks.
Changes to the production files listed in [.gitlab-ci.yml](.gitlab-ci.yml)
also trigger a CMSSW build and independent configuration checks in merge requests.
Manual pipelines run the build and checks too. The default sample is `m30`.
Set `FP_INPUT` to an absolute ROOT path to check only FastPUPPI after the build.
CI loads configurations with `edmConfigDump` without opening the ROOT file,
processing events or submitting jobs. You can start directly on lxplus.

## Setup on lxplus

Start in a fresh Bash shell on CERN lxplus. You need CMS software on CVMFS,
`cmssw-el8`, Python 3 with PyYAML, Git, `readelf`, a valid CERN login, read
access to the selected LHE or FPinputs and pileup samples, and write access to
your EOS destination. Real submissions also require HTCondor access. Check
`klist` and `condor_q` before submitting. The WebEOS dashboard is optional.
Keep the checkout and job logs in a persistent, writable directory, such as AFS.
Allow space for the sandbox and logs. The temporary build needs local scratch space.
Choose one setup method. If you already have
compiled areas, [reuse them for HTCondor](#reuse-compiled-afs-areas-for-htcondor)
and skip `bash setup.sh`.

### Build from scratch

Stay on the same node after setup. By default the build lives in temporary storage
and `.cmssw-build` stores its path.

```bash
git clone -b feature/ci-validation https://github.com/valecamagni/submission.git
cd submission
bash setup.sh
```

Users with GitLab project access can instead clone
`git@gitlab.cern.ch:vcamagni/submission.git` on the same branch.
Setup builds CMSSW and downloads both FastPUPPI scripts. To list available samples, run `python3 tests/prepare_configs.py --list-samples`.

### Reuse compiled AFS areas for HTCondor

If this checkout is in `CMSSW_14_0_9/src/submission`, run `cmsenv` there before
`submit.py --create`. With no selected setup build, the default EL8 areas are
`~/CMSSW_15_1_0_pre4` for FPinputs and `~/EleMu/CMSSW_15_1_0_pre4` for ntuples.
To override a saved build or choose different paths, set the release roots explicitly.

```bash
export INFP_AREA="$HOME/CMSSW_15_1_0_pre4"
export FP_AREA="$HOME/EleMu/CMSSW_15_1_0_pre4"
```

For each stage, the explicit area takes priority over `CMSSW_BUILD`, then
`.cmssw-build`, then the defaults above. Check the printed runtime path at
`--create`. Workers use a fresh 140X release and receive the selected 151X
production libraries and configurations. Rebuild changed C++ packages before
creating jobs. The local pipeline test and CI still use the setup build.

### Check EL8 compatibility

Condor workers use EL8 with glibc 2.28. Both `--create` and `--submit` use
`readelf` to inspect the shared libraries in the worker archive. If a library
requires a newer glibc, the command stops and lists the affected files.
A failed check during creation preserves the previous archive.

Build changed production packages inside `cmssw-el8` with
`SCRAM_ARCH=el8_amd64_gcc12`. The architecture name alone does not select
the operating system. When switching from EL9, use a clean build so that
SCRAM cannot reuse EL9 object files. Run `--create` again for the affected
stage, then `--dry-run`. The glibc check covers versioned dependencies,
while a CMSSW smoke test checks plugin initialization.

For a small run, follow the [100-event m50 example](#100-event-m50-example).

## Choose your starting point

**FPinputs** are the intermediate ROOT files that FastPUPPI reads.

| You have | Follow | Example |
| --- | --- | --- |
| LHE files | [A. Start from LHE files](#a-start-from-lhe-files) | `m30` |
| FPinputs on EOS | [B. Select existing FPinputs](#b-select-existing-fpinputs) | `QCD_Pt20To30_PU200` |

### A. Start from LHE files

Edit [submit_GENSIM_INFP_151X.yaml](submit_GENSIM_INFP_151X.yaml). For `m30`, the input is `${LHE_BASE}/m30/m30.lhe`.
The default inputs are in a CERN group area. If you do not have access,
set `export LHE_BASE=/absolute/path/to/LHE` to your own readable directory
containing `m30/m30.lhe` or `m50/m50.lhe`. Use a location readable on the
worker for batch jobs. For a local test only, set `LHE` to one absolute file path.
Change `Common.lhe_base` for all samples or `m30.input_files` for this sample only. Keep the `file:` prefix.

Each job runs four configurations in order. The YAML field `Configuration` lists their paths.

| Step | Configuration | Purpose |
| --- | --- | --- |
| LHE | [step0.py](configs/CMSSW_14_0_9/step0.py) | Convert LHE events to ROOT |
| GEN-SIM | [step1.py](configs/CMSSW_14_0_9/step1.py) | Simulate particles and detector response |
| DIGI | [step2.py](configs/CMSSW_14_0_9/step2.py) | Add pileup and digitize detector signals |
| INFP | [runInputs151X.py](https://github.com/p2l1pfp/FastPUPPI/blob/ac37b69b3ece44d94505495f953ea7fbe71ef9f4/NtupleProducer/python/runInputs151X.py) | Write FPinputs |

Edit the first three files in `configs/CMSSW_14_0_9/`. Setup gets the fourth from `p2l1pfp/FastPUPPI`.

```bash
sample=m30
```

Continue with [FastPUPPI settings](#fastpuppi-settings).

### B. Select existing FPinputs

Use only [submit_FP_151X.yaml](submit_FP_151X.yaml). For example, select the shared L1 Trigger QCD sample.

```bash
sample=QCD_Pt20To30_PU200
```

Its `input_directory` already points to the following EOS directory.

```text
/eos/cms/store/cmst3/group/l1tr/FastPUPPI/14_2_X/fpinputs_140X/v0/QCD_Pt20To30_PU200
```

For another sample, set `sample` to its YAML task name. Check that its `input_directory` contains the ROOT files directly.

### FastPUPPI settings

Keep the `sample` selected above. In [submit_FP_151X.yaml](submit_FP_151X.yaml), check these settings.

- `input_directory` selects the FPinputs. For `m30` it already matches the default output of A.
- `inline_customize` selects what to save, as detailed below.
- `Configuration` points to [runPerformanceNTuple.py](https://github.com/valecamagni/FastPUPPI/blob/b0b8e1a3ed4f07878a4b6565c6d56385cdd84ff5/NtupleProducer/python/runPerformanceNTuple.py), downloaded from `valecamagni/FastPUPPI`.

All 24 samples in `v151Xv0` use the following FastPUPPI customizations.

| Ntuple content | Calls in `inline_customize` |
| --- | --- |
| Level-1 particle-flow candidates | `saveCands()` |
| Seeded-cone jets and their constituents | `addSeededConeJets()`, `addJetConstituents(16)` |
| Neural-network PUPPI taus | `addNNPuppiTaus_v2()` |
| Track-matched electromagnetic objects (including TkEle), TkMu and standalone muons | `addTkEG()`, `addTkMu()`, `addStaMu()` |
| Reconstructed vertices | `addVertexes()` |
| Generator-level electrons, muons and photons | `addGenLep([11,13,22])` |
| Generator-level taus and their constituents | `addGenTaus()`, `addGenTauConstituents(5)` |
| Visible generator-level taus and their constituents | `addGenVisTaus()`, `addGenVisTausConstituents(5)` |

**Pileup information** is sample-dependent. Only the two `DYToTauTau` samples
and `MinBias_TuneCP5_14TeV-pythia8` enable `addPileupInfo()`. The other 21
samples, including `m50`, leave it commented out. This setting controls
what the ntuple records. The DIGI step separately controls pileup simulation.

## Local validation

Run **one** test on lxplus. Neither command submits jobs. This optional test
runs `cmsRun` and builds fresh areas if no setup build is selected. It ignores
`INFP_AREA` and `FP_AREA`. The `NEVENTS` setting below applies only to this test.

Run the quick checks from the repository root before processing events.

```bash
python3 -B tests/check_samples.py
python3 -B -m unittest discover -s tests -p 'test_*.py'
```

**A — From LHE**, run all five steps. The generator filter can reject events.
If the GEN-SIM output is empty, increase `NEVENTS` for the local test.

```bash
SAMPLE="$sample" bash tests/test_pipeline.sh --dry-run
SAMPLE="$sample" NEVENTS=5 bash tests/test_pipeline.sh
```

**B — From FPinputs**, run FastPUPPI only. This example uses one file from
the QCD directory above. For another task, change both `sample` and `input`.
The dry run also needs `FP_INPUT` to select the FastPUPPI-only path.

```bash
sample=QCD_Pt20To30_PU200
input=/eos/cms/store/cmst3/group/l1tr/FastPUPPI/14_2_X/fpinputs_140X/v0/QCD_Pt20To30_PU200/inputs140X_1-10.root
SAMPLE="$sample" FP_INPUT="$input" bash tests/test_pipeline.sh --dry-run
SAMPLE="$sample" FP_INPUT="$input" NEVENTS=5 bash tests/test_pipeline.sh
```

On success, the last line shows the local path to `perfNano.root`. If the test fails, check the log before submitting.
Local tests and CI use the standard paths in [prepare_configs.py](tests/prepare_configs.py). Changing only `cmssw_config` affects batch jobs.

## Submit production jobs

Run all commands from the repository root. Use the same shell for both stages.

| Option | Effect |
| --- | --- |
| `--create` | Reads the YAML, prepares the sandbox and job files, and creates the output directory if needed. Check the printed job count. |
| `--dry-run` | Runs `condor_submit -dry-run` on the prepared submission and writes `condor.ads` in the task's `conf/` directory. It neither queues jobs nor runs `cmsRun`. |
| `--submit` | Queues the prepared jobs. Repeating this can submit duplicates. |
| `--status` | Reports the task's Condor status and output directory. |

HTCondor batch names follow `<task>_<Common.name>_<version>`. For example,
`m50_gensim_infp_151Xv0` and `m50_fp_v151Xv0` appear in `condor_q`.

Repeat `--create` after changing settings or input files. The local task directory
depends on the task name and version, so changing the EOS destination alone
can still overwrite previously prepared job files.

### 100-event m50 example

Use this example instead of the general commands below. The checked-in
[signal YAML](submit_GENSIM_INFP_151X.yaml) requests **one 100-event job for
`m50`**. Check these settings before running a larger production.

```yaml
m50:
  input_files:
    - file:${LHE_BASE}/m50/m50.lhe
  crab: False
  splitting_mode: event_ranges
  splitting_granularity: 100
  job_flavor: workday
  max_events: 100
```

The job count is the integer part of their ratio. Choose an exact multiple
because any remainder is skipped. Use a fresh EOS destination for each test.

After setup, prepare the first job and check for `queue 1`. Use a new
destination on repeat runs to avoid mixing input files from different clusters.
Keep the same shell variables through both submissions. Always pass `--task`
for a single sample. Omitting it selects every task in the YAML.

```bash
sample=m50
export INFP_OUTPUT="/eos/user/${USER:0:1}/$USER/test_m50_100/inputs"
export FP_OUTPUT="/eos/user/${USER:0:1}/$USER/test_m50_100/ntuples"
signal=submit_GENSIM_INFP_151X.yaml
fp=submit_FP_151X.yaml
python3 submit.py -f "$signal" --task "$sample" --create
python3 submit.py -f "$signal" --task "$sample" --dry-run
grep '^queue' gensim_infp/151Xv0/m50/conf/condorSubmit.sub
```

Submit once after a successful dry run.

```bash
python3 submit.py -f "$signal" --task "$sample" --submit
python3 submit.py -f "$signal" --task "$sample" --status
```

Wait for `Cluster <id>: Done 1` from `--status` and check that the directory
contains exactly one FPinput. If the cluster is idle or running, repeat only
`--status`. The job log is `gensim_infp/151Xv0/m50/logs/condor.<id>.log`.
A warning about memory being adjusted to 12 GB for four cores can accompany
a successful submission. Look for the cluster ID before deciding to retry.
FastPUPPI groups files per job, so leave its `splitting_granularity` unchanged.

```bash
ls -lh "$INFP_OUTPUT/m50/4STEPS/151Xv0/"
python3 submit.py -f "$fp" --task "$sample" --create
python3 submit.py -f "$fp" --task "$sample" --dry-run
```

After checking the input and job counts, submit the second job.

```bash
python3 submit.py -f "$fp" --task "$sample" --submit
python3 submit.py -f "$fp" --task "$sample" --status
```

Once it succeeds, open the final file. If ROOT is unavailable in the current
shell, enter `cmssw-el8` from this checkout, run
`cd "$(cat .cmssw-build)/fp/CMSSW_15_1_0_pre4/src"` and then `cmsenv`.
With a precompiled area, use `cd "$FP_AREA/src"` instead. Keep `FP_OUTPUT`
set to the same destination.

```bash
root -l "$FP_OUTPUT"/m50/FP/v151Xv0/perfNano_*.root
```

At the ROOT prompt, compare the entry count with the FPinput and inspect
the generator-level tau counts and vertex position for the first ten events.
In a verified 100-event `m50` run, 30 events passed the generator filter and
all 30 reached the final tree. The accepted count can vary across runs.

```cpp
Events->GetEntries()
Events->Scan("nGenTaus:nGenVisTaus:GenVtx_z", "", "", 10)
```

### Produce FPinputs (A only)

**If you chose B, [skip to FastPUPPI](#submit-fastpuppi-jobs).**

Choose the EOS destination for FPinputs, then prepare the jobs.

```bash
export INFP_OUTPUT="/eos/user/${USER:0:1}/$USER/cms-production/inputs"
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task "$sample" --create
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task "$sample" --dry-run
```

**Check the count before submitting.** For example, `m30` requests 1,000,000 events at 250 events per job, or **4,000 jobs**.
For a smaller run, change `max_events` and `splitting_granularity` before `--create`.

```bash
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task "$sample" --submit
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task "$sample" --status
```

Wait for all jobs to succeed and check `$INFP_OUTPUT/$sample/4STEPS/151Xv0/`.
Keep the same shell and continue with FastPUPPI below.

### Submit FastPUPPI jobs

Choose the final EOS destination. Only files present at `--create` are included.
The local `FP_INPUT` variable does not narrow a batch submission. For a
single-file test, set the selected task's `input_directory` to an EOS
directory containing only the desired ROOT file. Check both counts before
submitting. The shared QCD directory can generate many jobs.

```bash
export FP_OUTPUT="/eos/user/${USER:0:1}/$USER/cms-production/ntuples"
python3 submit.py -f submit_FP_151X.yaml --task "$sample" --create
python3 submit.py -f submit_FP_151X.yaml --task "$sample" --dry-run
```

Check the file and job counts, then submit once.

```bash
python3 submit.py -f submit_FP_151X.yaml --task "$sample" --submit
python3 submit.py -f submit_FP_151X.yaml --task "$sample" --status
```

## Output files

**Final ntuples:** `$FP_OUTPUT/$sample/FP/v151Xv0/perfNano_*.root`. Each job checks the first event and required branches before copying its output to EOS.

[Required branches](tests/required_branches.txt) lists the SoftTauID inputs for
`PF_key=L1PFCands` and the FastPUPPI checks. Entries before the first `# producer:`
always apply. Each producer section applies when enabled in `inline_customize`.
Local tests and HTCondor use the same list. Recreate jobs after editing it.

<details>
<summary>Add a sample or change a FastPUPPI script</summary>

Copy a complete sample block, rename it and add its name to `Common.tasks`.
Update the input paths in both YAML files for A, or only in the FastPUPPI YAML for B.

To edit a downloaded script, copy the one you need after setup.

```bash
build=$(cat .cmssw-build)
cp -n "$build/CMSSW_15_1_0_pre4/src/FastPUPPI/NtupleProducer/python/runInputs151X.py" configs/
cp -n "$build/fp/CMSSW_15_1_0_pre4/src/FastPUPPI/NtupleProducer/python/runPerformanceNTuple.py" configs/
```

Before `--create`, set `cmssw_config` to `configs/runInputs151X.py` for mode `INFP`
or `configs/runPerformanceNTuple.py` for mode `FP`. Paths are relative to the repository root.

</details>


## Reference checks on lxplus

The following runs used the production code at `799678b`. A fresh HTTPS clone
and `bash setup.sh` were used for the last four rows. The counts are examples,
not acceptance thresholds. The generator filter and simulation can change them.

| Test | Input | Output Events |
| --- | --- | ---: |
| HTCondor, existing EL8 areas | 100 m50 LHE events | 30 |
| Local full chain | 5 m30 LHE events | 2 |
| Local FastPUPPI only | 5 QCD FPinput events | 5 |
| HTCondor FastPUPPI only | 30 existing m50 FPinput events | 30 |
| HTCondor full chain | 15 m50 LHE events, one job per stage | 5 |

For the 15-event run, both `max_events` and `splitting_granularity` were set
to 15 in a separate signal YAML. The main example still requests 100 events.
Check that the final tree has as many entries as its FPinputs and contains
the [required branches](tests/required_branches.txt) for the enabled producers.
The clean checkout was tested under a CERN account with CMS data access.
A dry run also succeeded with an empty home directory and no monitor.

## Private production monitor

### Open the dashboard

Open the [production dashboard](https://vcamagni.web.cern.ch/production/) and sign in with CERN SSO. The dashboard
opens directly for the owner. All data is embedded in the HTML, so keep
**Use .htaccess files** enabled, **Guest Access** disabled and the EOS
directory restricted. Verify the owner can open the dashboard and a denied
account cannot before publishing. The publisher checks the local rules but
cannot verify the portal settings.

Search by sample, version, cluster or submission date. Filter by stage or job
status. Expand **Settings, paths and logs** for a submission's configuration,
output directory and log path. Reconstructed entries are labelled separately.
Counts come from the Condor event logs. **Unknown** means the monitor has not
seen a matching event for one or more jobs.

### Follow a running job

For batches of up to 20 jobs, the monitor uses a single `condor_tail` snapshot
per running job per refresh when stdout has not yet been transferred. It reads
at most 64 KiB with a five-second timeout. If the worker is unreachable or the
last step marker is outside that window, the last confirmed stage is labelled
**Last observed**. A new execution attempt resets this information. Until
the first marker arrives the current step can remain unknown.
[CERN Batch](https://batchdocs.web.cern.ch/changelog/index.html#end-of-november-2025-stdouterr-streaming-from-jobs-no-longer-supported)
rejects submissions with `stream_output` or `stream_error` enabled. Recreate
old submit files with `--create` before retrying.
Each job has a separate progress bar for LHE, GEN-SIM, DIGI-RAW and FPinputs.
The second submission has its own FastPUPPI bar. Segments count completed
steps. Their duration and event counts can differ. A transfer failure can
occur after all processing steps have completed. Expand the job card to find
the log path. Large batches show aggregate job counts to limit log traffic.

To update both the terminal and WebEOS every minute, run this from the
repository root in an lxplus terminal after submission. You can leave `cmsenv` active.

```bash
/usr/bin/python3 -I production_monitor.py --watch
```

Keep the command running until the jobs finish. Ctrl+C stops only the watcher.
The web page checks for new snapshots every minute while visible
and jobs are pending. Older jobs can show their steps once Condor returns
stdout. A missing marker leaves the current step unknown.

### Recording and refresh

Skip this section to run without a dashboard. For a personal deployment,
configure a dedicated WebEOS subdirectory and set its `.htaccess` to the
following three lines, replacing `YOUR_CERN_USERNAME` with your login.

```apache
DirectoryIndex index.html
AuthType openid-connect
Require claim preferred_username:YOUR_CERN_USERNAME
```

After verifying access, create `~/private/fastpuppi-monitor/` under a private
AFS ACL. Write the absolute EOS directory path as the only line in its `site`
file. Run the publisher below and check that the page opens after SSO.

The monitor is enabled for this checkout when `~/private/fastpuppi-monitor/site`
exists. The directory must have owner-only AFS access. The private `site` file points to the dedicated WebEOS directory.
The HTML template is [monitor/index.html](monitor/index.html).

- `--create` snapshots the selected YAML settings, CMSSW paths, configuration
  hashes, requested resources and Git revision. A modified-file list identifies
  local changes but does not preserve their full contents.
- Each successful HTCondor `--submit` records the cluster and batch. Dry runs
  and CRAB submissions do not enter the history.
- `--submit` and `--status` refresh the page from the Condor event
  logs. Keep those logs until the job has reached a final state. For batches
  up to 20 jobs, the monitor also reads validation summaries from stdout.
- To refresh without submitting anything, run the command below from lxplus
  with or without `cmsenv` active. The browser refresh button reads the last published
  snapshot. **Refresh** does not query Condor. Without a separate scheduler,
  changes since the last publication appear after the next command above
  or the manual refresh below.

```bash
/usr/bin/python3 -I production_monitor.py
```

The publisher uses the lxplus system Python. When needed,
the command restarts itself without `LD_LIBRARY_PATH` and `LD_PRELOAD` to
avoid loading CMSSW's Python libraries. Your shell environment is unchanged.
An initial **Unknown** can appear before Condor writes the first log event.
A monitor error does not cancel a submitted job. Check `condor_q` before retrying.
The publisher writes
a single HTML file protected by WebEOS access rules. The source template
contains no submission history. Keep the private JSON records in AFS.
The publisher replaces the destination's `index.html` on every refresh.

The private backup `~/private/fastpuppi-monitor/index.html` also opens offline.
Keep the offline copy private because it contains the full history.
If publishing fails, rerun only the refresh command. Resubmitting creates duplicates.
