"""A4 builder injection; inherited strict stage entrypoints never accept A4.

Compilation and source completion are not acceptance. Full execution uses
explicit coordinator-owned serial PG, unchanged prior corpora and A4 detectors.
"""
from pathlib import Path
import json
from v25.harness.common import Unverified, sha256, assert_import_closure
from v25.harness.m1_build import publication_guard
from v25.harness.m1_a1_identity import package_rows, load, compare_packages, require
from v25.harness.m1_a3_build import A3Build, stable_reason as previous_reason
from v25.harness.m1_a4_identity import A4Inputs, RUST_FILES, validate_workspace, validate_profile

ROOT = Path(__file__).resolve().parents[2]


def stable_reason(error):
    import re
    text = str(error)
    return text if text.startswith('a4_') and re.fullmatch(r'[A-Za-z0-9_:-]{1,160}', text) else previous_reason(error)


class A4Build(A3Build):
    rust_files = RUST_FILES
    a4_driver = None

    def __init__(self, home, store, *, inputs=None, lint_budget=False):
        self.lint_budget = lint_budget
        self.a4_driver = None
        super().__init__(home, store, inputs=inputs or A4Inputs.capture())

    def validate_workspace(self, base, recipe, *, pending_lock=False):
        return validate_workspace(base, recipe, pending_lock=pending_lock)

    def copy_snapshot(self, path):
        # Match workspace_copy's relative-string order while preserving the
        # inherited lock filter, symlink rejection and complete size/SHA rows.
        return sorted(super().copy_snapshot(path), key=lambda row: row['path'])

    def artifact_modes(self):
        rows = super().artifact_modes()
        if self.a4_driver:
            path = Path(self.a4_driver['path'])
            require(not path.is_symlink() and path.stat().st_mode & 0o7777 == 0o700, 'a4_binary_mode')
            rows.append(dict(path=str(path), mode=0o700, size=path.stat().st_size, sha256=sha256(path.read_bytes())))
        return rows

    def assert_stable(self):
        if self.a4_driver:
            path = Path(self.a4_driver['path'])
            require(path.stat().st_size == self.a4_driver['size'] and sha256(path.read_bytes()) == self.a4_driver['sha256'], 'a4_driver_drift')
        return super().assert_stable()

    def freeze(self, *args, **kwargs): require(False, 'a4_inherited_freeze_forbidden')
    def verify(self, *args, **kwargs): require(False, 'a4_inherited_verify_forbidden')
    def verify_a2(self, *args, **kwargs): require(False, 'a4_inherited_a2_verify_forbidden')
    def verify_stage(self, document, *, pg_owner):
        from v25.harness.m1_a4_suite import run_regressions, run_pg
        from v25.harness.m1_a4_contracts import closure_controls, prior_a2_controls
        self.compile_candidate()
        self.cargo('rust-unit-tests-fake',self.crate,['test','--workspace','--lib','--bins','--no-default-features','--features','gate-fake','--locked','--offline'])
        self.command('a4-local-rust-tests', [self.a4_driver['path'], '--skip', 'replay', '--nocapture'])
        closure_controls(self)
        prior=run_regressions(self,self.store)
        a2_controls=prior_a2_controls(self,self.store)
        pg,rows,sql,detectors=run_pg(self,self.store,document,pg_owner=pg_owner)
        self.python_integer_environments()
        return self.seal_a4(prior,pg,detectors,a2_controls)

    def seal_a4(self, prior, pg, detectors, a2_controls):
        self.assert_stable();after=self.source_identity();assert_import_closure(after)
        require(after==self.source and prior==dict(a2=224813,a3=762,locks=3),'a4_final_prior_identity')
        require(pg['status']=='PASS_A4_PG_DRIVER' and pg['numeric_cases']==24672 and len(detectors)==27,'a4_final_receipt_set')
        identity=dict(format='v25-a4-candidate-identity',status='PASS_A4_CANDIDATE_EXECUTION',
            source_before=self.source,source_after=after,python_inputs=self.input_snapshot.python,
            tools=self.tools,cache=self.cache,dependency_sources=self.dependencies.verify(),
            copied_build_inputs=self.copies,config_profile=self.profile,commands=self.commands,
            binaries=self.binaries,a2_driver=self.driver,a3_driver=self.journal_driver,a4_driver=self.a4_driver,
            artifact_modes=self.artifact_modes(),mode_boundaries=self.mode_boundaries,prior=prior,pg=pg,
            detectors=detectors,a2_controls=a2_controls,independent_second_batch=False,scope_review=False,
            milestone_acceptance=False,m1_complete=False)
        self.store.write('final-a4-candidate-identity.json',identity);return identity

    def lint_only(self):
        # The ONE resource-limited authorization: metadata/lock inspection,
        # fmt check and clippy; no link/test/run/live/fixture/corpus preparation.
        import shutil
        free=shutil.disk_usage(ROOT).free
        require(free>=3*1024**3,'a4_lint_start_floor')
        self.store.write('lint-start-disk.json',dict(free_bytes=free,start_minimum=3*1024**3,scratch_limit=1024**3))
        self.lint_budget=True
        crate=self.workspace_copy('workspace');self.crate=crate
        self.toolchain();self.profile=validate_profile(crate,self.graphs(crate))
        compare_packages(package_rows(load(crate/'Cargo.lock')),self.packages)
        self.cargo('lint-fmt',crate,['fmt','--all','--','--check','--config-path',self.config/'rustfmt.toml'])
        self.cargo('lint-clippy-once',crate,['clippy','--workspace','--all-targets','--no-default-features','--features','gate-fake','--locked','--offline','--','-D','warnings'])
        self.assert_stable()
        result=dict(status='PASS_A4_CLIPPY_ONLY',source_before=self.source,source_after=self.source_identity(),
            tools=self.tools,cache=self.cache,dependency_sources=self.dependencies.verify(),commands=self.commands,
            profile=self.profile,linked=False,rust_tests_executed=False,pg_executed=False,a4_acceptance=False,m1_complete=False)
        self.store.write('lint-result.json',result);return result

    def disk_check(self,phase,*,minimum=1024**3):
        result=super().disk_check(phase,minimum=minimum)
        if getattr(self,'lint_budget',False):
            used=sum(p.stat().st_blocks*512 for p in self.disk_store.path.rglob('*') if p.is_file() and not p.is_symlink())
            self.disk_store.write('disk/lint-budget-'+str(self.disk_sequence)+'.json',dict(phase=phase,allocated_bytes=used,maximum=1024**3))
            require(used<=1024**3,'a4_lint_scratch_budget')
        return result
    def seal(self, *args, **kwargs): require(False, 'a4_inherited_seal_forbidden')

    def compile_candidate(self):
        """Future authorized batch only: fresh home/target, all original floors.

        Does not run Rust tests, PG or a product live binary, and does not emit
        PASS_A4. Formal orchestration must subsequently execute every driver,
        full A2/A3 corpora/locks/review controls and all A4 real-PG cases.
        """
        publication_guard(ROOT, self.store)
        crate = self.workspace_copy('workspace', pending_lock=True); self.crate = crate
        self.toolchain()
        self.cargo('regenerate-formal-lock', crate, ['generate-lockfile', '--offline'])
        expected = next(row for row in self.source['files'] if row['path'] == 'v25/rust/Cargo.lock')
        raw = (crate/'Cargo.lock').read_bytes()
        require(len(raw) == expected['size'] and sha256(raw) == expected['sha256'], 'a4_formal_lock_drift')
        self.pending_lock_copies.remove(str(crate)); self.copies[str(crate)] = self.copy_snapshot(crate)
        compare_packages(package_rows(load(crate/'Cargo.lock')), self.packages)
        self.profile = validate_profile(crate, self.graphs(crate))
        self.cargo('offline-fetch', crate, ['fetch', '--locked', '--offline'])
        self.cargo('fmt', crate, ['fmt', '--all', '--', '--check', '--config-path', self.config/'rustfmt.toml'])
        self.cargo('clippy-fake', crate, ['clippy', '--workspace', '--all-targets', '--no-default-features', '--features', 'gate-fake', '--locked', '--offline', '--', '-D', 'warnings'])
        self.cargo('build-fake-binaries', crate, ['build', '--workspace', '--bins', '--no-default-features', '--features', 'gate-fake', '--locked', '--offline'], target='candidate-target')
        self.binaries = self.binary_identity()
        self.cargo('compile-fake-tests-not-run', crate, ['test', '--workspace', '--no-run', '--no-default-features', '--features', 'gate-fake', '--locked', '--offline'])
        for stem, attr in [('a2_contract_driver', 'driver'), ('a3_journal_driver', 'journal_driver'), ('a4_db_clock_driver', 'a4_driver')]:
            paths = [p for p in (self.work/'checks-target/debug/deps').glob(stem+'-*') if p.is_file() and p.stat().st_mode & 0o111]
            require(len(paths) == 1 and paths[0].stat().st_mode & 0o7777 == 0o700, 'a4_driver_set_or_mode')
            path = paths[0]
            setattr(self, attr, dict(path=str(path), size=path.stat().st_size, sha256=sha256(path.read_bytes())))
        self.cargo('default-fake', crate, ['check', '--workspace', '--all-targets', '--locked', '--offline'])
        self.cargo('live-http-compile-only', crate, ['check', '-p', 'pg-agent-pump', '--bin', 'pg-agent-pump', '--no-default-features', '--features', 'live-http', '--locked', '--offline'])
        for label, features, marker in [('both-features', ['--features', 'gate-fake,live-http'], 'a1_transport_features_mutually_exclusive'), ('neither-feature', [], 'a1_transport_feature_required')]:
            self.cargo(label, crate, ['check', '-p', 'pg-agent-pump', '--lib', '--no-default-features', *features, '--locked', '--offline'], expected=101, diagnostic=marker)
        for binary in self.binaries:
            require(self.command('refusal-'+binary['name'], [binary['path'], '--a1-no-runtime'], expected=2, diagnostic='a1_skeleton_incomplete') == b'', 'a4_product_stdout')
        self.assert_stable(); after = self.source_identity(); assert_import_closure(after)
        identity = dict(format='v25-a4-compile-checkpoint', status='COMPILED_ONLY_NOT_ACCEPTANCE',
            source_before=self.source, source_after=after, tools=self.tools, cache=self.cache,
            dependency_sources=self.dependencies.verify(), commands=self.commands, config_profile=self.profile,
            binaries=self.binaries, a2_driver=self.driver, a3_driver=self.journal_driver, a4_driver=self.a4_driver,
            artifact_modes=self.artifact_modes(), mode_boundaries=self.mode_boundaries,
            rust_tests_executed=False, pg_executed=False, a4_acceptance=False, m1_complete=False)
        self.store.write('compile-checkpoint.json', identity)
        return identity
