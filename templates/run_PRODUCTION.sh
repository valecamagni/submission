#!/bin/bash
# The worker receives only this job's configurations and the selected EL8 runtime.
set -eo pipefail
cluster=$1
proc=$2
source ./params.sh
source /cvmfs/cms.cern.ch/cmsset_default.sh
export SCRAM_ARCH=el8_amd64_gcc12
scratch=$PWD

activate() {
    local release=$1 runtime
    scram project CMSSW "$release"
    if [[ $release == CMSSW_15_1_0_pre4 ]]; then
        tar -xzf sandbox.tgz -C "$release"
    fi
    cd "$release"
    runtime=$(scram runtime -sh)
    eval "$runtime"
    cd "$scratch"
    echo "Using $CMSSW_VERSION"
}

run_step() {
    echo "Running $1"
    cmsRun "$1"
    [[ -s $2 ]] || { echo "Missing or empty output: $2" >&2; exit 1; }
}

if [[ $MODE == 4STEPS ]]; then
    (
        activate CMSSW_14_0_9
        for step in 1 2 3; do
            run_step "job_config_step${step}_${proc}.py" "out_step${step}.root"
            if [[ $step == 2 ]]; then python3 validate_output.py out_step2.root; fi
            echo "Step complete: $step"
        done
    )
    config="job_config_step4_${proc}.py"
else
    config="job_config_${proc}.py"
fi
(
    echo "Starting final configuration: $config"
    activate CMSSW_15_1_0_pre4
    run_step "$config" "$OUTFILE"
    if [[ $MODE == FP ]]; then
        python3 validate_output.py "$OUTFILE" required_branches.txt
    else
        python3 validate_output.py "$OUTFILE"
    fi
    echo "Processing complete"
)

target="$OUTDIR/${OUTFILE%.*}_${cluster}_${proc}.${OUTFILE##*.}"
echo "Saving $target"
case "$target" in
    /eos/cms/*) xrdcp "$OUTFILE" "root://eoscms.cern.ch/$target" ;;
    /eos/user/*|/eos/home-*/*) xrdcp "$OUTFILE" "root://eosuser.cern.ch/$target" ;;
    *) cp "$OUTFILE" "$target" ;;
esac
