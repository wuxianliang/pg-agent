# B1 I2 formal-input checkpoint — root verification

2026-11-13。**FORMAL_INPUT_CHECKPOINT_ACCEPTED_ONLY。DP2未接受，I3 LOCKED，B1 UNVERIFIED/M1 INCOMPLETE。**

依据本次用户委托Oracle裁决及root amendment，原validator已对批准的精确binding正式实跑。批准声明保持原proposal路径，4670303 B / SHA `f64ee7de44a897de7f90c727196706dc56d2d8c107d580e00bbcf7570df86a42`，mode0600。旧声明及blocked记录、proposal形成时NOT_APPROVED状态均原样保留。

续推批 `prompt-exports/v25-m1-b1-i2-resume-20261113-01/`：

- `formal-inputs-01-terminal.json` 1029 B / `730481a714c53172bf9267c6e0d757f741131312a9fba463bb5833a83720f586`：actual_exit0、timeout=false，stderr为空。它是本地同步recorder的实际退出记录，不声称第二个独立process observer。
- `qualify-inputs.py` 4456 B / `a4c4c02549040694a712aa9547e765e9574c65147703f02f7b1a7ad52c4e5195`：root读取完整40行，核原external_binding_from_cli→external_identity→同binding B1Inputs.capture(full_python原closure)→check顺序，无validator替换或fallback。
- `QUALIFICATION-RESULT.json` 1895 B / `4e68f9162e34a7243e1daba40e2c541dfe669019ddbb8fa4e29cbbe57d0127ca`：root核其external/combined/before/after bytes/SHA；combined.external与正式external全等、after.source与combined.source全等、check完成、DP2_accepted/runtime_qualified均false。

实际scope：transition_files1443、epoch_rows2898、packages8、previous16777226/current16777230。750源aggregate `b8ecb28418e3fc19db4527e1a050c1c1eaf936c48d8b39bde119c1fe075a8295`。解释器沿用 `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B`，full-Python closure25793 B / `18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da`。该main路径只作既有解释器来源，不是源码checkout回退。

独立只读session `D4966ED7-55CE-4101-85E8-D4F0A36CDC80` completed，确认正式checkpoint可接受：独立重hash全部1443文件及1456 identity rows，复核2898 metadata/八restore mappings、750 source rows和Python135 closure/五provenance rows、root/branch/HEAD/empty staging。仍保留原1095非readset package文件metadata-only覆盖边界。source以实际manifest bytes为权威；未跟踪harness文件不能由“git diff为空”推导与HEAD相同。四个既有tracked文档修改仍是基线状态，不声称工作区clean。

本checkpoint只解锁剩余静态I2。新R4、source/closure/frozen面适用性、当前源full-spill容量测量、保守reserve、完整success readers/预冻谓词和fresh三lane包仍按各自实际交付核验。无prefix/FULL/PG/provider/Q/commit/push发生。本文件是独立进度回执，不改原protected文档或旧失败。
