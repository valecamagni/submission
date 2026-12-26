# CMS Phase-2 FastPUPPI ntuples

## Production workflow

| Where | What happens |
| --- | --- |
| GitLab CI | Checks code on push. Relevant merge requests and manual runs also build CMSSW and load configurations without processing events. |
| lxplus | Run a recommended test on five real events before submitting jobs. |
| HTCondor | Process the full sample in parallel. |
| EOS | Find the final ROOT ntuples. |

GitLab CI runs independently. You can start directly on lxplus.

## Setup on lxplus

Use a shell with EOS and HTCondor access. Stay on the same node after setup.

```bash
git clone -b feature/ci-validation git@gitlab.cern.ch:vcamagni/submission.git
cd submission
bash setup.sh
```

Setup builds CMSSW and downloads both FastPUPPI scripts. To list available samples, run `python3 tests/prepare_configs.py --list-samples`.

## Choose your starting point

**FPinputs** are the intermediate ROOT files that FastPUPPI reads.

| You have | Follow | Example |
| --- | --- | --- |
| LHE files | [A. Start from LHE files](#a-start-from-lhe-files) | `m30` |
| FPinputs on EOS | [B. Select existing FPinputs](#b-select-existing-fpinputs) | `QCD_Pt20To30_PU200` |

### A. Start from LHE files

Edit [submit_GENSIM_INFP_151X.yaml](submit_GENSIM_INFP_151X.yaml). For `m30`, the input is `${LHE_BASE}/m30/m30.lhe`.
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
- `inline_customize` selects what to save, such as jets, taus and vertices.
- `Configuration` points to [runPerformanceNTuple.py](https://github.com/valecamagni/FastPUPPI/blob/b0b8e1a3ed4f07878a4b6565c6d56385cdd84ff5/NtupleProducer/python/runPerformanceNTuple.py), downloaded from `valecamagni/FastPUPPI`.

## Local validation

Run **one** test on lxplus. Neither command submits jobs.

**A — From LHE**, run all five steps.

```bash
SAMPLE="$sample" NEVENTS=5 bash tests/test_pipeline.sh
```

**B — From FPinputs**, run FastPUPPI only. Replace the example path with one ROOT file from the selected directory.

```bash
SAMPLE="$sample" FP_INPUT=/absolute/path/to/inputs151X.root NEVENTS=5 bash tests/test_pipeline.sh
```

On success, the last line shows the local path to `perfNano.root`. If the test fails, check the log before submitting.
Local tests and CI use the standard paths in [prepare_configs.py](tests/prepare_configs.py). Changing only `cmssw_config` affects batch jobs.

## Submit production jobs

### Produce FPinputs (A only)

**If you chose B, [skip to FastPUPPI](#submit-fastpuppi-jobs).**

Choose the EOS destination for FPinputs, then prepare the jobs.

```bash
export INFP_OUTPUT="/eos/user/${USER:0:1}/$USER/cms-production/inputs"
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task "$sample" --create
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task "$sample" --dry-run
```

**Check the count before submitting.** The default is 1,000,000 events at 250 events per job, or **4,000 jobs**.
For a smaller run, change `max_events` and `splitting_granularity` before `--create`.

```bash
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task "$sample" --submit
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task "$sample" --status
```

Wait for all jobs to succeed and check `$INFP_OUTPUT/$sample/4STEPS/151Xv0/`.
Keep the same shell and continue with FastPUPPI below.

### Submit FastPUPPI jobs

Choose the final EOS destination. Only files present at `--create` are included.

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
