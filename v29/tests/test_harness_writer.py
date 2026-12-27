#!/usr/bin/env python3
"""HarnessWriter discard-state unit tests."""
from __future__ import annotations
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
CASES = 0

def check(v, label):
    global CASES
    CASES += 1
    if not v: raise AssertionError(label)

class Conn:
    autocommit = False
    closed = 0
    def __init__(self):
        self.commits = 0; self.rollbacks = 0
        self.fail_commit = False; self.fail_rollback = False
    def get_transaction_status(self): return 0
    def commit(self):
        self.commits += 1
        if self.fail_commit: raise RuntimeError("commit_failed")
    def rollback(self):
        self.rollbacks += 1
        if self.fail_rollback: raise RuntimeError("rollback_failed")
    def cursor(self): return None

def main():
    from v29.runtime.harness_writer import HarnessWriter
    c = Conn(); w = HarnessWriter(c)
    w.commit(); check(c.commits == 1 and not w.discarded, "commit passes")
    w.rollback(); check(c.rollbacks == 1 and not w.discarded, "rollback passes")
    check(w.get_transaction_status() == 0 and w.closed == 0 and w.autocommit is False, "delegation")
    c.fail_commit = True
    try: w.commit()
    except RuntimeError: pass
    else: check(False, "commit failure raised")
    check(w.discarded is True, "commit failure discards")
    c2 = Conn(); c2.fail_rollback = True; w2 = HarnessWriter(c2)
    try: w2.rollback()
    except RuntimeError: pass
    else: check(False, "rollback failure raised")
    check(w2.discarded is True, "rollback failure discards")
    print(f"PASS: {CASES} cases")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
