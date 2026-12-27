# CMS Phase-2 FastPUPPI ntuples

Produce ROOT ntuples for Level-1 trigger studies on CERN lxplus.

## Start on lxplus

From a fresh Bash shell with CMS CVMFS and EOS access, build the CMSSW areas
and test five events locally. Stay on the same node after setup.

```bash
git clone -b feature/ci-validation https://github.com/valecamagni/submission.git
cd submission
bash setup.sh
SAMPLE=m30 NEVENTS=5 bash tests/test_pipeline.sh
```

The test needs [readable LHE and pileup files](PRODUCTION.md#a-start-from-lhe-files).
It does not submit jobs.

## Submit to HTCondor

Check input paths, event counts and your EOS output directory before submitting.

- **Starting from LHE** — [Produce FPinputs](PRODUCTION.md#produce-fpinputs-a-only), check the files on EOS, then submit FastPUPPI separately.
- **Already have FPinputs** — [Select the files](PRODUCTION.md#b-select-existing-fpinputs) and [submit FastPUPPI](PRODUCTION.md#submit-fastpuppi-jobs).

See the [100-event m50 example](PRODUCTION.md#100-event-m50-example) and [expected ROOT output](PRODUCTION.md#output-files).

## Monitor jobs

[Open the FastPUPPI dashboard](https://vcamagni.web.cern.ch/production/) and sign in with CERN SSO.
Only the site owner has access. Search by sample or Condor cluster ID.
Anyone running jobs on lxplus can check their own queue with `condor_q`.

The dashboard shows the last published snapshot. To update it from the
configured checkout on lxplus, run this command and reload the page.

```bash
/usr/bin/python3 -I production_monitor.py
```

[Monitor setup and live tracking](PRODUCTION.md#private-production-monitor) · [Full production guide](PRODUCTION.md) · [GitLab CI](PRODUCTION.md#gitlab-ci)
