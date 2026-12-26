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

## Output checks

See the [software and processing steps](../PRODUCTION.md#software-and-processing-steps)
for the pinned revisions and intermediate files. The test stops if the
generation filter leaves no events. The final check uses
[validate_output.py](validate_output.py) and the generated
`required_branches.txt` in the working directory. It reads the first event
and checks the branches selected by the sample's tau producers.

## GitLab CI

[The validation job](../.gitlab-ci.yml) runs five events when started from the GitLab UI and retains
`production.log` for one week. Set the pipeline variable `SAMPLE` to select
a task and provide `FP_INPUT` for step 5 only.

For the default m30 validation, CI unpacks the first five events from
the production m30 LHE file (`tests/m30.lhe.gz`). Setting `LHE`, `LHE_BASE`
or `FP_INPUT` bypasses this fixture, as does requesting more than five events.
Other samples use their configured inputs. Production always uses its own inputs.

The CERN instance runner must have both `cvmfs` and `eos` tags enabled.
The job runs directly in the pinned CMS EL8 container. It needs GitHub
access and permission to read the selected input and pileup files.
The runner does not inherit your lxplus credentials.
Pushes do not trigger validation. The GitLab form defaults to `m30`.
