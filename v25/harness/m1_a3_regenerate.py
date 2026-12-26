"""Independent deterministic generation; never reads the approved full fixture."""
import argparse
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v25.harness.common import canonical,private_file_excl,sha256
from v25.harness.m1_a3_contracts import freeze

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True,type=Path);args=parser.parse_args()
    document=freeze()
    raw=canonical(document)+b'\n';private_file_excl(args.output,raw)
    print(__import__('json').dumps(dict(cases=len(document['cases']),size=len(raw),sha256=sha256(raw))))
    return 0
if __name__=='__main__': raise SystemExit(main())
