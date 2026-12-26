"""Check that the performance ntuple contains readable event data."""

import sys
from pathlib import Path

import ROOT


def validate(path, required=None):
    with ROOT.TFile.Open(path) as source:
        if source.TestBit(ROOT.TFile.kRecovered):
            raise ValueError(f"{path} required ROOT recovery")
        events = source.Get("Events")
        if not events or not events.InheritsFrom("TTree"):
            raise ValueError(f"Missing Events tree in {path}")
        entries = events.GetEntries()
        if not entries:
            raise ValueError(f"No events in {path}. Check the generation filter and try a larger NEVENTS.")
        if required is None:
            print(f"Found {entries} events in {path}")
            return
        if events.GetEntry(0) <= 0:
            raise ValueError(f"Cannot read the first event in {path}")
        required = [name.strip() for name in required if name.strip() and not name.lstrip().startswith("#")]
        missing = sorted(name for name in required if not events.GetBranch(name))
        if missing:
            raise ValueError(f"Missing required branches in {path}: {missing}")
        print(f"Validated {path} with {entries} Events entries and {len(required)} required branches")


if __name__ == "__main__":
    validate(sys.argv[1], Path(sys.argv[2]).read_text().splitlines() if len(sys.argv) > 2 else None)
