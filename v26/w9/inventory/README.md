# v26 W9 Lane A — offline inventory/source-pin baseline

Scope: Lane A only. The scanner performs an offline filesystem inventory of the
W2–W8 and offline-integration protected inputs named by the W9 plan. It does
not run upstream gates, use network/provider/database access, adjudicate P1–P5,
or write outside `v26/w9/inventory/**`.

Generate the baseline from the repository root:

```bash
python3 v26/w9/inventory/generate_inventory.py
```

Outputs:

- `generated/baseline-inventory.json` — full artifact/run inventory, scan-root
  coverage, availability, recomputed sha256/byte pins, classification,
  protected-input status, evidence-class hints, cache exclusions, and
  plan-pin verification.
- `generated/baseline-source-pins.json` — flattened source-pin projection for
  downstream Lane B/C consumers.

Smoke test:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 v26/w9/inventory/test_inventory.py
```

Interpretation boundaries:

- Hashes are recomputed from current local bytes. Planning-time hashes are
  verification inputs only, never trusted as evidence.
- Untracked/local files under deterministic scan roots are included.
- `vendor/`, `target/`, `__pycache__/`, `.build/`, and evidence-local
  `build-cache/` directories are recorded only as excluded non-evidentiary
  support directories; their contents are not enumerated or pinned as evidence.
- `missing`, `unreadable`, and `unstable` availability values are explicit.
  Instability means inode/size/mtime changed during hashing. File symlinks are
  disclosed as symlinks; target bytes are pinned only when the resolved target
  stays inside the repository, and outside-repository targets are not hashed.
- Evidence-class values are hints derived from the W9 plan baseline. They are
  not proposition verdicts and do not close any gap or contradiction.
