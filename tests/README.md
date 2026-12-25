# Run the m20 production test on EL8

From the repository root on lxplus, run one event with two threads.

```bash
cmssw-el8 -- env NEVENTS=1 NCPU=2 bash tests/test_m20.sh
```

The first run downloads the required packages from GitHub and builds them
in local scratch space. It needs CVMFS, Git with sparse checkout support,
and network access to GitHub. Event processing also needs access to EOS
for the default LHE input and pileup files. No personal CMSSW checkout
or local patch files are required.

## Build once and reuse on the same node

```bash
build=$(mktemp -d "${TMPDIR:-/tmp}/m20-build.XXXXXXXX")
cmssw-el8 -- bash tests/setup.sh "$build"
cmssw-el8 -- env M20_BUILD="$build" bash tests/test_m20.sh --dry-run
cmssw-el8 -- env M20_BUILD="$build" NEVENTS=1 NCPU=2 bash tests/test_m20.sh
```

A dry run prepares all five configurations without running `cmsRun`.
Without `M20_BUILD`, it also builds the software. To reuse a successful
one-command build, set `M20_BUILD` to the printed work directory.
Use a fresh directory when changing a pinned commit or release.

| Variable | Default | Purpose |
| --- | --- | --- |
| `NEVENTS` | 5 | Events to process |
| `NCPU` | 4 | Requested threads |
| `BUILD_JOBS` | 2 | Parallel SCRAM build jobs |
| `LHE` | First m20 input in `submit_GENSIM_INFP_151X.yaml` | Absolute path to the LHE input |
| `M20_BUILD` | New temporary build | Directory containing a completed build |

## Software and outputs

[setup.sh](setup.sh) creates three SCRAM areas using `el8_amd64_gcc12`.
Steps 4 and 5 use separate builds because EleMu has different `TkEm` and
`PFTau` data formats. The links below identify the exact source revisions.

| Steps | CMSSW | Configuration and plugins | Output |
| --- | --- | --- | --- |
| 1–3 | CMSSW_14_0_9 | [Production configurations](../configs/CMSSW_14_0_9) | `out_step1.root` through `out_step3.root` |
| 4 | [15_1_0_pre4 inputs](https://github.com/valecamagni/cmssw/commit/dbac8aee03b4f67886c6df26b4269e9b5c13758b) | [FastPUPPI input configuration](https://github.com/p2l1pfp/FastPUPPI/commit/ac37b69b3ece44d94505495f953ea7fbe71ef9f4) | `inputs151X.root` |
| 5 | [15_1_0_pre4 EleMu](https://github.com/valecamagni/cmssw/commit/56a829b3fea2d1ca77883220d3dfe4869f973131) | [FastPUPPI ntuple producer](https://github.com/valecamagni/FastPUPPI/commit/b0b8e1a3ed4f07878a4b6565c6d56385cdd84ff5) | `perfNano.root` |

Each run prints the work directory containing configurations, logs, and
ROOT files. [validate_output.py](validate_output.py) opens `perfNano.root`,
reads the first entry of the `Events` tree, and checks for `nGenTaus`,
`nGenVisTaus`, and all 16 branches from `L1nnPuppiTaus_pfIdx0` through
`L1nnPuppiTaus_pfIdx15`.

## GitLab CI

[The m20 job](../.gitlab-ci.yml) runs one event and retains the log for
one week. It requires a GitLab shell runner tagged `cmssw-el8` with the
same CVMFS, GitHub, and EOS access as the interactive command. The runner
must provide the `cmssw-el8` wrapper and a writable scratch directory.
A GitHub push alone does not start this GitLab job.
