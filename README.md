# Submission tools for batch job management (CERN HT-Condor & CMS CRAB)

## EL8 production on HTCondor

Run these commands from the repository root on lxplus. You need Python 3
with PyYAML, Git, CVMFS, the `cmssw-el8` wrapper, HTCondor and access to
the input and output storage. Build on a node with enough local scratch
space. Run the optional [pipeline test](tests/README.md) before production.

```bash
bash setup.sh
SAMPLE=m30 NEVENTS=5 NCPU=2 bash tests/test_pipeline.sh
```

The setup downloads pinned sources and compiles the INFP and FastPUPPI
areas separately. It records the temporary build path in the ignored
`.cmssw-build` file. Stay on the same node for job creation. To use an
existing build instead, export `CMSSW_BUILD=/absolute/path/to/build`.
For an explicit new build directory, create it first and run
`bash setup.sh "$CMSSW_BUILD"`. Only the no-argument form updates the
local pointer.

### Create and check the signal jobs

```bash
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task m30 --create
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task m30 --dry-run
```

Check the job count before submitting. The default m30 production processes
1,000,000 input events in 4,000 jobs of 250 events each. For a small trial,
copy the YAML and set `max_events` and `splitting_granularity` to 5 for
the selected task and use `ncpu: 2`. The generation filter can reject
all events in a small trial. Increase the number of events if this happens. Use a separate version for trial outputs. Use the same
YAML and task selection for every command. Omitting `--task` selects
**all tasks** in `Common.tasks`. Repeat `--task` to select several samples.

`--create` writes the configurations and a runtime archive under
`<name>/<version>/`. The worker receives the archive and its own
configuration files through HTCondor. Steps 1–3 use CMSSW_14_0_9 from
CVMFS. Step 4 loads the INFP archive in CMSSW_15_1_0_pre4. The worker
does not need access to the build directory. Keep the generated files
available until all jobs finish. Use a new version when changing a
production that is still queued.

`--dry-run` asks HTCondor to parse the generated submit file and saves
the job descriptions in `conf/condor.ads` without queueing jobs.
Only run the following commands when ready to submit.

```bash
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task m30 --submit
python3 submit.py -f submit_GENSIM_INFP_151X.yaml --task m30 --status
```

### Produce the ntuples

Wait for the first batch to finish and verify the input files. The signal
tasks in the FP YAML read the corresponding `4STEPS/151Xv0` output
directories. If you changed that version, update `input_directory` too.
Background tasks use their individual input directories.

```bash
python3 submit.py -f submit_FP_151X.yaml --task m30 --create
python3 submit.py -f submit_FP_151X.yaml --task m30 --dry-run
# Submit after reviewing the job count and input directory.
python3 submit.py -f submit_FP_151X.yaml --task m30 --submit
python3 submit.py -f submit_FP_151X.yaml --task m30 --status
```

### Storage and job settings

Set these environment variables before `--create` to override the defaults.
Use absolute paths. Worker nodes must be able to read the input files
and write the output directory. EOS outputs are copied with `xrdcp`.

| Variable | Default |
| --- | --- |
| `LHE_BASE` | Shared LHE directory under `/eos/cms/store/cmst3/group/l1tr/vcamagni/L1TauID/DATA/LHE` |
| `BACKGROUND_BASE` | Shared DY and MinBias input directory specified by `Common.background_base` in the FP YAML |
| `INFP_OUTPUT` | `/eos/user/<initial>/<username>/cms-production/inputs` |
| `FP_OUTPUT` | `/eos/user/<initial>/<username>/cms-production/ntuples` |

Each output name includes the Condor cluster and process IDs. Check
`<name>/<version>/<task>/logs/` for stdout, stderr and the Condor event log.
The YAML controls CPU count, memory, splitting and job flavour. The
`production_area` field selects the runtime archive (`inputs` or `ntuple`).
The tasks in `submit_INFP_151X.yaml` still use CRAB. They require a CRAB
environment and are separate from the two HTCondor submissions above.

## Configuration file



The conf file uses the `YAML` format. You can find several examples in this directory. Most of the parameters should be self explenatory. 
Each task corresponds to a sample.

The tool supports:
* **HT-Condor local submission**: each task will be mapped to a dedicated condor cluster.
Input files can be specified via the dataset name using one of:
   * `input_dataset`: official DBS dataset name
   * `input_directory`: directory where the files sit.
   * `input_files`: the same file set is used for all jobs.
   
The implemented input splitting modes are: `file_based` (meant to work with `input_dataset` and `input_directory`),  `lumi_based` (in the sense of LS) and `events_ranges` (meant to work with `input_files`).
For the `job_flavor` and other condor parameters please refer to the [CERN Condor documentation](http://batchdocs.web.cern.ch/batchdocs/local/index.html)

* **CRAB remote submission**: this is controlled setting the `crab: True` parameter. In this case the input needs to be specified using `input_dataset` and for the configuration of `splitting_mode` and `splitting_granularity` you need to refer to the [CMS CRAB Sw Guide](https://twiki.cern.ch/twiki/bin/view/CMSPublic/SWGuideCrab). The rest of the parameters can be customized via the template file `crab_MODE.py` (see the documentation about the template structure in the following).


## How to modify the template structure

If you want to add a new set of templates you need to define a new mode (`MODE`) customizing the relevant files in the directory
`templates/`.

Note the code assumes that all string starting with `TEMPL_` are variables in the templated files that need to be replaced.

The templated files are of 4 kinds:
1. `condorSubmit_MODE.sub`: this defines the structure of the Condor submission file. If you don't need to modify it you can use the `condorSubmit_DEFAULT.sub` one (see [CERN Condor documentation](http://batchdocs.web.cern.ch/batchdocs/local/index.html)). (This is only used when submitting via HT-Condor).
2. `jobCustomization_MODE_cfg.py.` which defines what needs to be changed for the configuration of each `cmsRun` job of the cluster. (This is only used when submitting via HT-Condor).
3. `run_MODE.sh`: this is the script which actually gets executed on the node, setups the config and calls cmsRun. Again a `run_DEFAULT.sh` exists and should work for most cases. (This is only used when submitting via HT-Condor).
4. `crab_MODE.py` is the templated crab configuration file.  (This is only used when submitting via Crab3).

Note that if the yaml configuration defines a mode that is not implemented for a certain file the script will fall back to the corresponding file in `DEFAULT` mode.
