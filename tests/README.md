# Run CMS production tests on EL8

For HTCondor production with the same build, see the [submission guide](../README.md).

Choose a sample from the production YAML files. To list the available
names and input modes, run this command from the repository root on
lxplus with Python 3 and PyYAML.

```bash
python3 tests/prepare_configs.py --list-samples
```

## Run all five steps from LHE

Samples with an LHE input in [the generation YAML](../submit_GENSIM_INFP_151X.yaml)
and a matching [FastPUPPI task](../submit_FP_151X.yaml) support the full
chain. These currently include `m20`, `m30`, `m40`, `m50`, `m60`, `m70`,
`m80`, and `m90`. For example, run five events at the m30 mass point.

```bash
cmssw-el8 -- env SAMPLE=m30 NEVENTS=5 NCPU=2 bash tests/test_pipeline.sh
```

The test uses the first LHE file for the selected sample. Set `LHE` to
override the path with a compatible input. To add a new mass point, add
the same task name to both YAML files with its input and customizations.

The generation filter can reject events. If step 2 produces an empty Events
tree, the test stops before digitization. Increase `NEVENTS` and check the
step 2 log if no events pass.

## Run only FastPUPPI from an INFP ROOT file

Every task in the FastPUPPI YAML supports step 5. For tasks without an
LHE configuration, including the DY, QCD, MinBias, and top samples, supply
an existing INFP file. Replace the example path with the absolute path
to a compatible file for the selected sample.

```bash
cmssw-el8 -- env SAMPLE=QCD_Pt20To30_PU200 FP_INPUT=/path/to/inputs151X.root \
    NEVENTS=1 bash tests/test_pipeline.sh
```

`FP_INPUT` skips steps 1–4. Do not set both `LHE` and `FP_INPUT`.
Both modes use the sample's `inline_customize` settings.

The first run downloads the required packages from GitHub and builds them
in local scratch space. It needs CVMFS, Git with sparse checkout support,
and network access to GitHub. Event processing also needs access to EOS
for the default LHE input and pileup files. No personal CMSSW checkout
or local patch files are required.

## Build once and reuse on the same node

```bash
build=$(mktemp -d "${TMPDIR:-/tmp}/production-build.XXXXXXXX")
cmssw-el8 -- bash setup.sh "$build"
cmssw-el8 -- env CMSSW_BUILD="$build" SAMPLE=m30 bash tests/test_pipeline.sh --dry-run
cmssw-el8 -- env CMSSW_BUILD="$build" SAMPLE=m30 NEVENTS=5 NCPU=2 bash tests/test_pipeline.sh
```

A dry run prepares the selected configurations without running `cmsRun`.
It builds the software if neither `CMSSW_BUILD` nor the local
`.cmssw-build` file selects an existing build. To reuse a successful
one-command build, set `CMSSW_BUILD` to the printed work directory.
Use a fresh directory when changing a pinned commit or release.

| Variable | Default | Purpose |
| --- | --- | --- |
| `SAMPLE` | `m20` | Task name in the FastPUPPI YAML |
| `FP_INPUT` | Unset | Absolute path to an INFP ROOT file for step 5 only |
| `NEVENTS` | 5 | Events to process |
| `NCPU` | 4 | Requested threads |
| `BUILD_JOBS` | 2 | Parallel SCRAM build jobs |
| `LHE` | First input for the selected sample in `submit_GENSIM_INFP_151X.yaml` | Absolute path to the LHE input |
| `CMSSW_BUILD` | Local build recorded by `bash setup.sh`, or a new temporary build | Directory containing a completed build |

## Software and outputs

[setup.sh](../setup.sh) creates three SCRAM areas using `el8_amd64_gcc12`.
Steps 4 and 5 use separate builds because EleMu has different `TkEm` and
`PFTau` data formats. The setup pins exact commits on
[production-infp-el8](https://github.com/valecamagni/cmssw/tree/production-infp-el8)
and [production-fp-el8](https://github.com/valecamagni/cmssw/tree/production-fp-el8).
Changing the sample does not require switching branches.

| Steps | CMSSW | Configuration and plugins | Output |
| --- | --- | --- | --- |
| 1–3 | CMSSW_14_0_9 | [Production configurations](../configs/CMSSW_14_0_9) | `out_step1.root` through `out_step3.root` |
| 4 | [15_1_0_pre4 inputs](https://github.com/valecamagni/cmssw/commit/dbac8aee03b4f67886c6df26b4269e9b5c13758b) | [FastPUPPI input configuration](https://github.com/p2l1pfp/FastPUPPI/commit/ac37b69b3ece44d94505495f953ea7fbe71ef9f4) | `inputs151X.root` |
| 5 | [15_1_0_pre4 EleMu](https://github.com/valecamagni/cmssw/commit/56a829b3fea2d1ca77883220d3dfe4869f973131) | [FastPUPPI ntuple producer](https://github.com/valecamagni/FastPUPPI/commit/b0b8e1a3ed4f07878a4b6565c6d56385cdd84ff5) | `perfNano.root` |

Each run prints the work directory containing configurations, logs, and
ROOT files. [validate_output.py](validate_output.py) opens `perfNano.root`,
reads the first entry of the `Events` tree, and checks the branches expected from the
enabled tau producers, including `nGenTaus`,
`nGenVisTaus`, and all 16 branches from `L1nnPuppiTaus_pfIdx0` through
`L1nnPuppiTaus_pfIdx15`.

## GitLab CI

[The production job](../.gitlab-ci.yml) runs five events by default and retains
`production.log` for one week. Set the pipeline variable `SAMPLE` to select
a task and provide `FP_INPUT` for step 5 only. It requires a GitLab shell runner tagged `cmssw-el8` with the
same CVMFS, GitHub, and EOS access as the interactive command. The runner
must provide the `cmssw-el8` wrapper and a writable scratch directory.
A GitHub push alone does not start this GitLab job.
