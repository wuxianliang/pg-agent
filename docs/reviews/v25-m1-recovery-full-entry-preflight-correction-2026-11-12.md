# FULL entry preflight correction — SOURCE_READY

2026-11-12. Root authorized exactly one formal line at outer.py:293 after sealing runtime02. **SOURCE_READY only. All21 controls UNRUN; B1 UNVERIFIED, M1 INCOMPLETE, PG NONE. No runtime03 or PASS transfer.**

The installed native psycopg2 parse_dsn is still called with valid empty connection info and checked for an empty result. Import qualifier, failure reason, closure/identity, old R1 defaults, test IDs/bodies, Guardian/admission and ownership remain unchanged. No database/network or loader-ability execution occurred.

Runtime02 failed before driver Popen while scanning encoded intent. Unchanged common._SECRET_PATTERNS index5 matched canonical offsets6390..19689, SHA `8121fc6ac79117f514a474c3d97f1a99ccc922a765d1b9918327e9da9a44619f`, across actual_argv[5] and argv[5]. No individual argv string matched the six patterns. Root accepted the named representability collision, not real-credential proof. The correction removes the unnecessary synthetic DSN literal; no scanner weakening/bypass, encoding workaround or omission of actual_argv.

The failed delivery was sealed first:

- Report `docs/reviews/v25-m1-recovery-full-entry-execution-result-runtime02-2026-11-12.md`:4911 bytes / SHA `65c609ec6efe9cb95202205bface08899da6fcfd9988813bbc564a80edc26df5`.
- Manifest `prompt-exports/v25-m1-recovery-full-entry-20261112-01/runtime-02/seal/DELIVERY-MANIFEST.json`:15378 bytes / SHA `a5b01a2fb39e26333f50d97e4842bd0d61625c531a82b609bba4f1adb48faf2f`.
- Original stderr1807 bytes / SHA `43e244937e22c6da2fd385b435e56117451e86b465cfd5c3452e4fa483b18745`. Original outer bytes are sealed in runtime02/seal/outer-before.py. All21 remain UNRUN/0.

## Exact change

```diff
--- outer.py before
+++ outer.py after
@@ -291,5 +291,5 @@
             importlib.import_module(name)
         from psycopg2.extensions import parse_dsn
-        need(parse_dsn('dbname=b1_entry_preflight')=={'dbname':'b1_entry_preflight'}, 'psycopg2_ability')
+        need(parse_dsn('')=={}, 'psycopg2_ability')
         loaded={n:m.__spec__.origin for n,m in sorted(sys.modules.items())
             if n.split('.')[0] in ('psycopg2','psutil','platformdirs','fasteners','_virtualenv')}
```

## Static observations

```json
{
  "source_count": 743,
  "source_aggregate": "656e59b95e595c6a6d6c76e4d93ccdb53f235890355d0f165d92fd0b121969fa",
  "outer_before_size": 52079,
  "outer_before_sha256": "31fb37d59db6246d6a9fadf67375a4ddcfbdcbfaf8643ac145ef5c21cb2289d0",
  "outer_after_size": 52025,
  "outer_after_sha256": "6adea8e1def3bf110c02c10a7ccc15b4a0ef891c387e9197cf60f9f1e2f5f0ed",
  "outside_line_bytes_identical": true,
  "source_and_embedded_AST": "PARSED_ONLY",
  "common_unchanged_sha256": "15187fda5d86b7503ef3d6d8f587ba28a5df22eccb43aa5ea5217c3883d3dcf6",
  "new_canonical_intent_size": 27035,
  "new_canonical_intent_sha256": "692b406dab65c10a98429c6d6e9d38a459995f49d4b4318a750b8c2962a35e90",
  "six_pattern_matches": 0,
  "individual_argv_matches": 0,
  "old_argv_bootstrap_equals_AST_reconstruction": true,
  "other_frozen_readset_rows_preserved": 925,
  "static_rows_preserved": 42,
  "runtime02_manifest_inventory_preserved": true
}
```

Verification used stdlib AST, byte comparison, typed metadata/xattr/SHA reads and static serialization of the explicit approved spec. The original argv bootstrap matched AST reconstruction; proposed bootstrap was rebuilt from corrected literals, retaining both argv and actual_argv. No unchanged six-pattern rule matches the proposed canonical intent or individual argv strings. This establishes representability for this explicit spec, not general scanner/runtime qualification. Future execution requires freshly bound command/input/source pins and actual process identity.

The still743-file source has a new aggregate above; old743 bec0191f… has no PASS transfer. All925 other frozen readset rows and42 static rows matched, as did the sealed runtime02 manifest inventory/report. Runtime01/02, poisoned store, static delivery/review, plan/coordlog, closure and other formal paths were untouched. R4 private preparation and broad historical evidence were excluded.

An initial read-only AST helper assumed the wrong expression shape and stopped at its own assertion before any report write; the corrected helper follows the actual FULL_SUPPORT + literal.replace expression. Neither helper ran project code, a test, bootstrap or subprocess. No audit/selfcheck, runtime03 or general review was run. Source is stopped for root's exact-line review and final joint pin.
