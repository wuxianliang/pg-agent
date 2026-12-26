"""A3 stage subclass of the reviewed isolated A1/A2 build machinery."""
from pathlib import Path
import json
from v25.harness.common import canonical, sha256, assert_import_closure
from v25.harness.m1_build import publication_guard
from v25.harness.m1_a1_identity import package_rows, load, compare_packages, require
from v25.harness.m1_a2_build import A2Build, stable_reason as a2_reason
from v25.harness.m1_a3_identity import A3Inputs, RUST_FILES, validate_workspace, validate_profile

ROOT = Path(__file__).resolve().parents[2]

def stable_reason(error):
    import re
    reason = str(error)
    return reason if reason.startswith('a3_') and re.fullmatch(r'[A-Za-z0-9_:-]{1,160}', reason) else a2_reason(error)

class A3Build(A2Build):
    rust_files = RUST_FILES
    a3_files = None
    journal_driver = None
    extra_inputs = None
    fixture_seed = None
    mutation_driver = None
    def __init__(self, home, store, *, inputs=None):
        self.mode_boundaries=[];self.mode_command=None;self.mode_edge=0
        super().__init__(home, store, inputs=inputs or A3Inputs.capture())
        self.extra_inputs = []
    def validate_workspace(self, base, recipe, *, pending_lock=False):
        return validate_workspace(base, recipe, pending_lock=pending_lock)
    def command_environment(self, target):
        env = super().command_environment(target)
        if self.fixture_seed is not None: env['PYTHONHASHSEED']=str(self.fixture_seed)
        if self.a3_files is not None:
            env.update(V25_A3_REQUEST_FILE=str(self.a3_files[0]), V25_A3_RESPONSE_FILE=str(self.a3_files[1]))
        return env
    def artifact_modes(self):
        rows=list(getattr(self,'binaries',None) or [])
        rows += [row for row in (getattr(self,'driver',None),self.journal_driver,self.mutation_driver) if row]
        result=[]
        for row in rows:
            path=Path(row['path']);mode=path.stat().st_mode & 0o7777
            require(not path.is_symlink() and mode==0o700,'a3_binary_mode')
            result.append(dict(path=str(path),mode=mode,sha256=sha256(path.read_bytes()),size=path.stat().st_size))
        return result
    def command(self,label,argv,**kwargs):
        self.mode_command=label;self.mode_edge=0
        try: return super().command(label,argv,**kwargs)
        finally: self.mode_command=None
    def assert_stable(self):
        modes=self.artifact_modes()
        self.mode_boundaries.append(dict(command=self.mode_command,edge='before' if self.mode_edge==0 else 'after',artifacts=modes));self.mode_edge+=1
        if self.mutation_driver:
            path=Path(self.mutation_driver['path'])
            require(path.stat().st_size==self.mutation_driver['size'] and sha256(path.read_bytes())==self.mutation_driver['sha256'],'a3_mutant_driver_drift')
        for row in self.extra_inputs or []:
            path = Path(row['path'])
            require(path.is_file() and not path.is_symlink() and path.stat().st_size == row['size'] and sha256(path.read_bytes()) == row['sha256'], 'a3_replay_input_drift')
        if self.journal_driver:
            path = Path(self.journal_driver['path'])
            require(path.is_file() and sha256(path.read_bytes()) == self.journal_driver['sha256'] and path.stat().st_size == self.journal_driver['size'], 'a3_driver_drift')
        return super().assert_stable()
    def freeze(self, *args, **kwargs): require(False, 'a3_a1_freeze_forbidden')
    def verify(self, *args, **kwargs): require(False, 'a3_a1_verify_forbidden')
    def verify_a2(self, *args, **kwargs): require(False, 'a3_a2_verify_forbidden')
    def bind_input(self, path):
        row = dict(path=str(path), size=path.stat().st_size, sha256=sha256(path.read_bytes()))
        self.extra_inputs.append(row)
        return row
    def verify_stage(self, a2_request, a2_response, a3_request, a3_response):
        self.request_identity = dict(path=str(a2_request),size=a2_request.stat().st_size,sha256=sha256(a2_request.read_bytes()))
        self.store.write('replay-input-identity.json', self.request_identity)
        self.store.write('journal-input-identity.json', self.bind_input(a3_request))
        publication_guard(ROOT, self.store)
        crate = self.workspace_copy('workspace', pending_lock=True); self.crate = crate
        self.toolchain()
        self.cargo('regenerate-formal-lock', crate, ['generate-lockfile', '--offline'])
        expected = next(row for row in self.source['files'] if row['path'] == 'v25/rust/Cargo.lock')
        raw = (crate/'Cargo.lock').read_bytes()
        require(len(raw)==expected['size'] and sha256(raw)==expected['sha256'], 'a3_formal_lock_drift')
        self.pending_lock_copies.remove(str(crate)); self.copies[str(crate)] = self.copy_snapshot(crate)
        compare_packages(package_rows(load(crate/'Cargo.lock')), self.packages)
        self.profile = validate_profile(crate, self.graphs(crate))
        self.cargo('offline-fetch', crate, ['fetch', '--locked', '--offline'])
        self.cargo('fmt', crate, ['fmt','--all','--','--check','--config-path',self.config/'rustfmt.toml'])
        self.cargo('clippy-fake',crate,['clippy','--workspace','--all-targets','--no-default-features','--features','gate-fake','--locked','--offline','--','-D','warnings'])
        self.cargo('build-fake-binaries',crate,['build','--workspace','--bins','--no-default-features','--features','gate-fake','--locked','--offline'],target='candidate-target')
        self.binaries=self.binary_identity()
        require(a2_request.is_file() and not a2_response.exists() and not a3_response.exists(),'a3_replay_files')
        self.replay_files=(a2_request,a2_response); self.a3_files=(a3_request,a3_response)
        try:
            self.cargo('rust-tests-fake',crate,['test','--workspace','--no-default-features','--features','gate-fake','--locked','--offline','--','--nocapture'])
        finally: self.replay_files=None;self.a3_files=None
        for stem in ('a2_contract_driver','a3_journal_driver'):
            drivers=[p for p in (self.work/'checks-target/debug/deps').glob(stem+'-*') if p.is_file() and p.stat().st_mode & 0o111]
            require(len(drivers)==1,'a3_driver_set')
            row=dict(path=str(drivers[0]),size=drivers[0].stat().st_size,sha256=sha256(drivers[0].read_bytes()))
            if stem=='a2_contract_driver': self.driver=row
            else: self.journal_driver=row
        self.store.write('driver-binaries.json',dict(a2=self.driver,a3=self.journal_driver))
        self.cargo('default-fake',crate,['check','--workspace','--all-targets','--locked','--offline'])
        self.cargo('live-http-compile-only',crate,['check','-p','pg-agent-pump','--bin','pg-agent-pump','--no-default-features','--features','live-http','--locked','--offline'])
        for label,features,marker in [('both-features',['--features','gate-fake,live-http'],'a1_transport_features_mutually_exclusive'),('neither-feature',[],'a1_transport_feature_required')]:
            self.cargo(label,crate,['check','-p','pg-agent-pump','--lib','--no-default-features',*features,'--locked','--offline'],expected=101,diagnostic=marker)
        for binary in self.binaries:
            require(self.command('refusal-'+binary['name'],[binary['path'],'--a1-no-runtime'],expected=2,diagnostic='a1_skeleton_incomplete')==b'','a3_product_stdout')
        self.python_integer_environments()
        self.seal('build-identity.json','PASS_A3_BUILD')
    def seal(self,name,status):
        self.assert_stable(); after=self.source_identity()
        require(after==self.source,'a3_source_drift');assert_import_closure(after)
        identity=dict(format='v25-a3-build-identity',v=1,stage='A3',status=status,source_before=self.source,source_after=after,
            python_inputs=self.input_snapshot.python,tools=self.tools,cache=self.cache,dependency_sources=self.dependencies.verify(),
            dependency_manifest_sha256=self.dependencies.manifest_sha256,copied_build_inputs=self.copies,config_profile=self.profile,
            binaries=self.binaries,driver_binary=self.driver,journal_driver=self.journal_driver,replay_input=self.request_identity,
            extra_inputs=self.extra_inputs,commands=self.commands,artifact_modes=self.artifact_modes(),mode_boundaries=self.mode_boundaries,mutation_driver=self.mutation_driver,first_driver_execution='guarded Cargo test creation/run; inherited umask0077 plus immediate actual mode and fixed tool/source association',live_http='compiled_only_never_run',milestone_acceptance=False,m1_complete=False)
        self.store.write(name,identity);return identity
