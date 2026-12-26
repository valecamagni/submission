# Submit CMS Phase-2 production jobs

## Validate on CERN GitLab

1. Open [New pipeline](https://gitlab.cern.ch/vcamagni/submission/-/pipelines/new) and select your branch.
2. Set `SAMPLE` (for example `m30`). Leave `FP_INPUT` empty for the full
   signal chain. For FastPUPPI only, enter the absolute path to an INFP ROOT file.
3. Run the pipeline. When **validate** passes, open its log.

GitLab tests five events and checks the output ROOT file. It never submits
jobs. It uses the [shared CERN runner](tests/README.md#gitlab-ci).

## Submit on lxplus

You need access to HTCondor and EOS. For existing FastPUPPI inputs, skip step 2.

### 1. Set up once

Copy the commands at the end of the **validate** log into a fresh lxplus
shell. They check out the tested commit, run setup and set `sample`.
Stay in that shell for the steps below.

If you use GitHub directly, run these commands instead.

```bash
git clone -b feature/ci-validation https://github.com/valecamagni/submission.git
cd submission
bash setup.sh
sample=m30
```

### 2. Produce FastPUPPI inputs from signal LHE files

**The default is 4,000 jobs per mass point.** For a smaller run, follow
the [one-job example](PRODUCTION.md#41-start-with-one-small-batch-job).

Prepare the jobs and check the count. These commands do not submit anything.

```bash
inputs=submit_GENSIM_INFP_151X.yaml
python3 submit.py -f "$inputs" --task "$sample" --create
python3 submit.py -f "$inputs" --task "$sample" --dry-run
```

Submit when the count is correct.

```bash
python3 submit.py -f "$inputs" --task "$sample" --submit
python3 submit.py -f "$inputs" --task "$sample" --status
```

**Wait for all jobs to finish successfully before step 3.** The next
batch uses only the files present when you run `--create`.

### 3. Produce the final ntuples

For signals, the [FP configuration](submit_FP_151X.yaml) already points
to the output of step 2. For backgrounds, set `sample` to the YAML task
name, for example `sample=QCD_Pt20To30_PU200`, and check its `input_directory`.

```bash
fp=submit_FP_151X.yaml
python3 submit.py -f "$fp" --task "$sample" --create
python3 submit.py -f "$fp" --task "$sample" --dry-run
```

Check the input file count and job count, then submit.

```bash
python3 submit.py -f "$fp" --task "$sample" --submit
python3 submit.py -f "$fp" --task "$sample" --status
```

Find your final ROOT files in your EOS home directory.

```bash
ls "/eos/user/${USER:0:1}/$USER/cms-production/ntuples/$sample/FP/v151Xv0/"
```

Keep `--task "$sample"` to select one sample. Omitting it selects **all tasks**.

[Local tests](tests/README.md) · [Custom paths](PRODUCTION.md#2-choose-inputs-and-output-directories) · [CRAB backgrounds](PRODUCTION.md#5-prepare-background-inputs) · [Full production guide](PRODUCTION.md)
