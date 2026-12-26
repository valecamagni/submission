# CMS Phase-2 FastPUPPI ntuples

## Setup on lxplus

```bash
git clone -b feature/ci-validation git@gitlab.cern.ch:vcamagni/submission.git
cd submission
bash setup.sh
sample=m30
SAMPLE="$sample" NEVENTS=5 NCPU=2 bash tests/test_pipeline.sh
```

## HTCondor production

Run the commands below twice on the same node. For existing INFP files, skip the local test and start at 2.

1. Signal inputs — `cfg=submit_GENSIM_INFP_151X.yaml` (**4,000 jobs per mass point**).
2. Ntuples — `cfg=submit_FP_151X.yaml` **after all input jobs succeed**.

```bash
python3 submit.py -f "$cfg" --task "$sample" --create
python3 submit.py -f "$cfg" --task "$sample" --dry-run
```

Check the job count before submitting.

```bash
python3 submit.py -f "$cfg" --task "$sample" --submit
python3 submit.py -f "$cfg" --task "$sample" --status
```

[Production guide](PRODUCTION.md)
