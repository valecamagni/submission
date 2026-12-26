#!/usr/bin/env bash
# Run inside EL8. Use --dry-run to prepare configs without reading EOS or running cmsRun.
set -eo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
sample=${SAMPLE:-m20}
dry=false
case "$*" in
    --dry-run) dry=true ;;
    "") ;;
    *) echo "Usage: bash tests/test_pipeline.sh [--dry-run]" >&2; exit 2 ;;
esac

if [[ $(rpm -E '%{rhel}') != 8 ]]; then
    exec cmssw-el8 -- bash "$repo/tests/test_pipeline.sh" "$@"
fi
if [[ -z ${CMSSW_BUILD:-} && -f "$repo/.cmssw-build" ]]; then
    CMSSW_BUILD=$(cat "$repo/.cmssw-build")
fi
echo "Sample: $sample"
source /cvmfs/cms.cern.ch/cmsset_default.sh
export SCRAM_ARCH=el8_amd64_gcc12
work=$(realpath "$(mktemp -d "${TMPDIR:-/tmp}/production.XXXXXXXX")")
echo "Work directory: $work"
build=$work
if [[ -n ${CMSSW_BUILD:-} ]]; then
    build=$(realpath -e "$CMSSW_BUILD")
    [[ -f "$build/.production-el8-ready" || -f "$build/.m20-el8-ready" ]] || { echo "Incomplete EL8 build: $build" >&2; exit 1; }
else
    bash "$repo/setup.sh" "$build" 2>&1 | tee "$work/build.log"
fi
cmssw140="$build/CMSSW_14_0_9"
cmssw151="$build/CMSSW_15_1_0_pre4"
fp_area="$build/fp/CMSSW_15_1_0_pre4"

activate() {
    local runtime
    cd "$1"
    runtime=$(scram runtime -sh)
    eval "$runtime"
    echo "Using $CMSSW_VERSION"
    cd "$work"
}

run_step() {
    local step=$1 config=$2 output=$3
    echo "Step $step: cmsRun $config -> $output"
    [[ -s "$config" ]] || { echo "Missing $config" >&2; exit 1; }
    if "$dry"; then return; fi
    cmsRun "$config" 2>&1 | tee "step$step.log"
    [[ -s "$output" ]] || { echo "Missing or empty $output" >&2; exit 1; }
}

(activate "$cmssw151"; command -v cmsRun)

# Keep the SCRAM environments independent.
(
    activate "$cmssw140"
    options=(--sample "$sample")
    if "$dry"; then options+=(--dry-run); fi
    if [[ -n ${LHE:-} ]]; then options+=(--lhe "$LHE"); fi
    if [[ -n ${FP_INPUT:-} ]]; then options+=(--fp-input "$FP_INPUT"); fi
    python3 -B "$repo/tests/prepare_configs.py" --workdir "$work" \
        --cmssw151 "$cmssw151" --fp-area "$fp_area" "${options[@]}" \
        --nevents "${NEVENTS:-5}" --ncpu "${NCPU:-4}" 2>&1 | tee prepare.log
    if [[ -n ${FP_INPUT:-} ]]; then exit 0; fi
    run_step 1 job_config_step1_0.py out_step1.root
    run_step 2 job_config_step2_0.py out_step2.root
    if ! "$dry"; then python3 "$repo/tests/validate_output.py" out_step2.root; fi
    run_step 3 job_config_step3_0.py out_step3.root
)
(
    if [[ -n ${FP_INPUT:-} ]]; then exit 0; fi
    activate "$cmssw151"
    run_step 4 job_config_step4_0.py inputs151X.root
)
(
    activate "$fp_area"
    run_step 5 job_config_0.py perfNano.root
    if ! "$dry"; then python3 "$repo/tests/validate_output.py" perfNano.root required_branches.txt; fi
)
if "$dry"; then
    echo "Dry run complete. No events processed."
else
    echo "Output: $work/perfNano.root"
fi
