#!/usr/bin/env bash
# GitLab only. Each invocation starts in a fresh EL8 container.
set -eo pipefail
source /cvmfs/cms.cern.ch/cmsset_default.sh
export SCRAM_ARCH=el8_amd64_gcc12
repo=$PWD
old=CMSSW_14_0_9
new=CMSSW_15_1_0_pre4

activate() {
    local runtime
    runtime=$(cd "$1" && scram runtime -sh)
    eval "$runtime"
}

case "$1" in
    yaml|python)
        scram project CMSSW "$old"
        activate "$old"
        if [[ $1 == yaml ]]; then
            python3 -B tests/check_samples.py
        else
            python3 -m py_compile submit.py production_monitor.py tests/*.py configs/CMSSW_14_0_9/*.py
            python3 -B -m unittest discover -s tests -p 'test_*.py'
        fi
        ;;
    build)
        mkdir build
        bash setup.sh "$repo/build"
        # Preserve symlinks and SCRAM metadata across runner workspaces.
        tar -C build --exclude='*/tmp' -czf areas.tar.gz "$old" "$new" "fp/$new"
        activate "build/$old"
        options=()
        if [[ -n ${FP_INPUT:-} ]]; then options+=(--fp-input "$FP_INPUT"); fi
        python3 -B tests/prepare_configs.py --dry-run --sample "$SAMPLE" --workdir generated \
            --cmssw151 "$repo/build/$new" --fp-area "$repo/build/fp/$new" "${options[@]}"
        ;;
    1|2|3|4|5)
        area=$old
        config="job_config_step${1}_0.py"
        if [[ $1 == 4 ]]; then area=$new; fi
        if [[ $1 == 5 ]]; then area="fp/$new"; config=job_config_0.py; fi
        mkdir -p build
        tar -C build -xzf areas.tar.gz "$area"
        (cd "build/$area/src" && scram b ProjectRename)
        activate "build/$area"
        cd generated
        echo "Loading $config in $CMSSW_VERSION"
        PYTHONPATH="$PWD:${PYTHONPATH:-}" edmConfigDump -o expanded.py "$config"
        test -s expanded.py
        python3 -m py_compile expanded.py
        ;;
    *) exit 2 ;;
esac
