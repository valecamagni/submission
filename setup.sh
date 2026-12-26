#!/usr/bin/env bash
# Build the three EL8 areas from pinned GitHub commits in an empty directory.
set -eo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
if [[ $(rpm -E '%{rhel}') != 8 ]]; then
    exec cmssw-el8 -- bash "$repo/setup.sh" "$@"
fi
if [[ $# == 0 ]]; then
    parent=$(mktemp -d "${TMPDIR:-/tmp}/production-build.XXXXXXXX")
else
    parent=$(realpath -e "$1")
fi
echo "Building in $parent"
source /cvmfs/cms.cern.ch/cmsset_default.sh
export SCRAM_ARCH=el8_amd64_gcc12
export GIT_TERMINAL_PROMPT=0
release=CMSSW_15_1_0_pre4
inputs="$parent/$release"
ntuple="$parent/fp/$release"
for area in "$parent/CMSSW_14_0_9" "$inputs" "$ntuple" "$parent/.production-el8-ready"; do
    [[ ! -e "$area" ]] || { echo "Already exists: $area" >&2; exit 1; }
done

# Keep Git metadata outside the SCRAM source trees. Fetch only the requested paths.
fetch_sources() {
    local name=$1 repo=$2 revision=$3 dest=$4
    shift 4
    local checkout="$parent/checkouts/$name"
    echo "Fetching $repo at $revision"
    git init -q "$checkout"
    (
        cd "$checkout"
        git remote add origin "https://github.com/$repo.git"
        git config remote.origin.promisor true
        git config remote.origin.partialclonefilter blob:none
        git fetch -q --depth=1 --filter=blob:none --no-tags origin "$revision"
        [[ $(git rev-parse FETCH_HEAD) == "$revision" ]]
        git sparse-checkout init --no-cone
        printf '/%s\n' "$@" | git sparse-checkout set --no-cone --stdin
        git checkout -q --detach FETCH_HEAD
        mkdir -p "$dest"
        tar -cf - -- "$@" | tar -xf - -C "$dest"
    )
}

cd "$parent"
scram project CMSSW CMSSW_14_0_9
scram project CMSSW "$release"
mkdir -p fp
(cd fp && scram project CMSSW "$release")

common=(DataFormats/L1TCorrelator DataFormats/L1TParticleFlow L1Trigger/Phase2L1ParticleFlow)
fetch_sources inputs valecamagni/cmssw dbac8aee03b4f67886c6df26b4269e9b5c13758b \
    "$inputs/src" "${common[@]}" L1Trigger/TrackTrigger SimTracker/TrackTriggerAssociation
fetch_sources input-config p2l1pfp/FastPUPPI ac37b69b3ece44d94505495f953ea7fbe71ef9f4 \
    "$inputs/src/FastPUPPI" NtupleProducer/python/runInputs151X.py

# EleMu uses different TkEm and PFTau formats from the input producer.
fetch_sources elemu valecamagni/cmssw 56a829b3fea2d1ca77883220d3dfe4869f973131 \
    "$ntuple/src" "${common[@]}" PhysicsTools/HepMCCandAlgos/{BuildFile.xml,src,python,plugins}
fetch_sources ntuple valecamagni/FastPUPPI b0b8e1a3ed4f07878a4b6565c6d56385cdd84ff5 \
    "$ntuple/src/FastPUPPI" NtupleProducer/{BuildFile.xml,plugins,src,python/runPerformanceNTuple.py}

for area in "$inputs" "$ntuple"; do
    (cd "$area/src" && scram b -j "${BUILD_JOBS:-2}")
done
touch "$parent/.production-el8-ready"
if [[ $# == 0 ]]; then
    printf '%s\n' "$parent" > "$repo/.cmssw-build"
fi
echo "Ready. To select this build explicitly, export CMSSW_BUILD=$parent"
