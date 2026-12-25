"""Check that the m20 performance ntuple contains readable event data."""

import sys

import ROOT


def validate(path):
    with ROOT.TFile.Open(path) as source:
        if source.TestBit(ROOT.TFile.kRecovered):
            raise ValueError(f"{path} required ROOT recovery")
        events = source.Get("Events")
        if not events or not events.InheritsFrom("TTree"):
            raise ValueError(f"Missing Events tree in {path}")
        required = {"nGenTaus", "nGenVisTaus"}
        required.update(f"L1nnPuppiTaus_pfIdx{i}" for i in range(16))
        missing = sorted(name for name in required if not events.GetBranch(name))
        if missing:
            raise ValueError(f"Missing m20 branches in {path}: {missing}")
        entries = events.GetEntries()
        if not entries or events.GetEntry(0) <= 0:
            raise ValueError(f"No readable first event in {path}")
        print(f"Validated {path} with {entries} Events entries")


if __name__ == "__main__":
    validate(sys.argv[1])
