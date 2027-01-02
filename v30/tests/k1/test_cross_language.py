#!/usr/bin/env python3
"""V30 K1.8 cross-language gate: Blood vs Rust x Direct vs Review.

Segments
  A  policy semantics: 16 goldens x 4 artifacts (64 cells) against independent
     expectations (`k18_oracle`), plus derived/forced/starved/tampered controls,
     comparator self-check and cross-mode anti-vacuity.
  B  real PostgreSQL trajectories: four combinations through the product normal
     runner and real agentd owner (Direct publishes at p4; Review publishes at p5
     after an affirmative review on a payload whose seed%4 != 2), plus designed
     Review denial coverage on seed%4 == 2 payloads and a PG negative matrix
     where every rejected/conflict/readonly-replay case leaves protected rows
     byte-identical.
  C  cross-process recovery: SIGKILL of worker processes at two cut points (after
     first model settle+readback, before p2 claim; after Review p4 settle, before
     p5 claim) with supervisor-owned hash-chained owner invocation logs and
     row/byte-level prefix immutability.

Discipline
  * Offline: every build and round child runs under sandbox-exec `deny network*`.
  * Temporary files live only on `/Volumes/develop/temp/pg-agent` (v30/AGENTS.md 2.1).
  * Blood is consumed read-only from the K0.2 delivery; Rust artifacts are rebuilt
    from `v30/plugins/policies/rust/guest_policy.rs` and checked against
    `rust-policy.lock.json`.
  * Two fresh PG clusters per full run; `built` binaries are pinned once and their
    digests re-verified before and after every round. Round results are compared
    for exact equality on all normalized fields.

Run (two rounds, all segments):

    uv run --frozen --offline --no-sync python -B v30/tests/k1/test_cross_language.py \
        --segment all --rounds 2
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pwd
import subprocess as sp
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'v30/tests/k0'))
sys.path.insert(0, str(ROOT / 'v30/tests/k1'))

import k18_oracle as oracle  # noqa: E402

WIT = 'v30/contracts/wit/harness.wit'
PROFILE = 'v30/contracts/runner/profile.json'
RUST_LOCK = 'v30/contracts/runner/rust-policy.lock.json'
ENGINE_LOCK = 'v30/contracts/runner/engine.lock.json'
SOURCE = 'v30/plugins/policies/rust/guest_policy.rs'

DERIVED = 'derived-review-done-two-offers'
FORCED = 'forced-review-only-offer'
DEFAULT_SCRATCH = Path('/Volumes/develop/temp/pg-agent')
TEST_CODE_FILES = ('test_cross_language.py', 'k18_oracle.py', 'k18_pg.py',
                   'k18_restart.py', 'k18_owner_proxy.py')


def test_code_digests():
    return {n: sha(ROOT / 'v30/tests/k1' / n) for n in TEST_CODE_FILES}


def need(ok, code):
    if not ok:
        raise ValueError(code)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def load_json(rel):
    return json.loads((ROOT / rel).read_bytes())


def build_rust(lock, guest_rustc, wasm_tools, outdir):
    """Rebuild both Rust policies from source and require the locked digests."""
    recipe = lock['build']['recipe']
    outdir.mkdir(parents=True)
    need(sha(ROOT / SOURCE) == lock['build']['source_sha256'], 'RUST_SOURCE_DRIFT')
    need(sha(ROOT / WIT) == lock['wit']['sha256'], 'WIT_DRIFT')
    built = {}
    for mode in ('direct', 'review'):
        core = outdir / f'{mode}.core.wasm'
        argv = [str(guest_rustc), '--edition', recipe['edition'],
                '--target', recipe['target'], '-' + recipe['opt'],
                '--crate-type', recipe['crate_type'], '-C', 'panic=' + recipe['panic']]
        for arg in recipe['link_args']:
            argv += ['-C', 'link-arg=' + arg]
        for prefix, repl in recipe['remap_path_prefix'].items():
            argv += ['--remap-path-prefix', f'{prefix}={repl}']
        argv += ['--cfg', recipe['cfg'][mode], '-o', str(core), str(ROOT / SOURCE)]
        sp.check_output(argv, cwd=ROOT, stderr=sp.PIPE, timeout=300)
        embed = outdir / f'{mode}.embed.wasm'
        comp = outdir / f'{mode}.component.wasm'
        holes = {WIT: str(ROOT / WIT), '<core>': str(core), '<embed>': str(embed),
                 '<component>': str(comp)}
        for step in recipe['wasm_tools']:
            wargv = [str(wasm_tools)] + [holes.get(a, a) for a in step]
            sp.check_output(wargv, cwd=ROOT, stderr=sp.PIPE, timeout=120)
        need(sha(core) == lock['artifacts'][mode]['core_sha256'], f'RUST_CORE_DRIFT:{mode}')
        need(sha(comp) == lock['artifacts'][mode]['component_sha256'], f'RUST_COMPONENT_DRIFT:{mode}')
        built[mode] = comp
    return built


def blood_paths(engine_lock, delivery):
    delivery = Path(delivery)
    out = {}
    for mode in ('direct', 'review'):
        p = delivery / f'{mode}.wasm'
        need(p.is_file() and sha(p) == engine_lock['artifact_sha256'][mode], f'BLOOD_DRIFT:{mode}')
        out[mode] = p
    return out


def run_cell(driver, profile, artifact, digest, decision_input, cwd):
    payload = canonical({'op': 'fixture', 'input': decision_input}) + b'\n'
    rows = [json.loads(x) for x in sp.check_output(
        [str(driver), str(profile), str(artifact), digest],
        input=payload, cwd=str(cwd), stderr=sp.PIPE, timeout=120).splitlines()]
    need(1 <= len(rows) <= 2, 'DRIVER_ROWS:' + str(len(rows)))
    return rows[0], (rows[1] if len(rows) == 2 else {})


def view(obs):
    sel = obs.get('selection')
    return {
        'class': obs.get('class'), 'code': obs.get('code'), 'call_started': obs.get('call_started'),
        'selection': None if not isinstance(sel, dict) else {
            'offer_id': sel.get('offer_id'), 'next_state': sel.get('next_state'),
            'binding': sel.get('binding'), 'point_no': sel.get('point_no'),
            'revision': sel.get('revision'),
        },
    }


def segment_a(round_dir, table, digests, contract, driver, profile):
    """64 golden cells + controls + comparator and cross-mode anti-vacuity."""
    cells, observations = [], []
    for kind, mode, vid, record in oracle.cells(contract):
        key = f'{kind}:{mode}'
        adm, obs = run_cell(driver, profile, table[(kind, mode)], digests[key],
                            contract['inputs'][vid], round_dir)
        need(adm.get('admitted') is True, f'ADMISSION:{key}:{vid}:{adm.get("code")}')
        fails = oracle.compare(record, obs, contract['inputs'][vid])
        cells.append({'artifact': kind, 'mode': mode, 'vector': vid, 'expect': record,
                      'observed': view(obs), 'failures': fails})
        observations.append((mode, vid, obs, contract['inputs'][vid]))
    need(not [c for c in cells if c['failures']], 'A_SEGMENT_MISMATCH')
    selfcheck = oracle.selfcheck(contract, observations)
    need(selfcheck['complete'], 'COMPARATOR_SELFCHECK')

    # Card K1.8 negative: a policy hardcoding a numeric offer ID must fail the
    # operation-identity comparator on vectors that remap offer IDs.
    hardcoded_failures = 0
    for kind, mode, vid, record in oracle.cells(contract):
        if record['kind'] != 'selection':
            continue
        fixed_id = 41 if mode == 'direct' else 73
        fake = {'class': 'selection', 'code': None, 'call_started': True,
                'selection': {'offer_id': fixed_id, 'next_state': []}}
        _op, err = oracle.operation_of(fake, contract['inputs'][vid])
        if err is None:
            fails = oracle.compare(record, fake, contract['inputs'][vid])
            # Count only cases where the numeric ID maps to a DIFFERENT operation,
            # not cases that merely differ in next_state.
            if any(f[0] == 'operation' for f in fails):
                hardcoded_failures += 1
    need(hardcoded_failures >= 2, f'HARDCODED_OFFER_ID_NOT_CAUGHT:{hardcoded_failures}')

    cross = {}
    for kind in ('blood', 'rust'):
        differing = mismatched = 0
        for cell in cells:
            if cell['artifact'] != kind or cell['mode'] != 'direct':
                continue
            other = oracle.expectation(contract, 'review', cell['vector'])
            if other == oracle.expectation(contract, 'direct', cell['vector']):
                continue
            differing += 1
            if oracle.compare(other, cell['observed'], contract['inputs'][cell['vector']]):
                mismatched += 1
        need(differing >= 3 and mismatched == differing, 'CROSS_MODE_INDISTINCT:' + kind)
        cross[kind] = {'differing_vectors': differing, 'detected': mismatched}

    controls = {}
    derived = json.loads(json.dumps(contract['inputs']['decision-07']))
    derived['state'] = [1]
    for kind, mode in oracle.ARTIFACTS:
        key = f'{kind}:{mode}'
        adm, obs = run_cell(driver, profile, table[(kind, mode)], digests[key], derived, round_dir)
        need(adm.get('admitted') is True, f'DERIVED_ADMISSION:{key}')
        rec = {'kind': 'selection', 'operation': {'op': 'publish', 'arg': 9}, 'next_state': []}
        controls[f'{DERIVED}:{key}'] = {'failures': oracle.compare(rec, obs, derived),
                                        'observed_code': obs.get('code')}
    forced = {
        'decision': {'point_no': '4', 'revision': '7', 'binding': '11' * 32},
        'steps_left': 1, 'tokens_left': '1024', 'time_left_ms': '60000', 'state': [],
        'facts': [{'kind': 'answer-candidate', 'reference': 9, 'summary': '', 'truncated': False}],
        'offers': [{'id': 73, 'operation': {'op': 'ask', 'arg': 'review-only'}, 'min_steps': 1}],
    }
    for kind, mode in oracle.ARTIFACTS:
        key = f'{kind}:{mode}'
        adm, obs = run_cell(driver, profile, table[(kind, mode)], digests[key], forced, round_dir)
        need(adm.get('admitted') is True, f'FORCED_ADMISSION:{key}')
        sel = obs.get('selection') or {}
        op, _op_err = oracle.operation_of(obs, forced) if obs.get('class') == 'selection' else (None, None)
        controls[f'{FORCED}:{key}'] = {'class': obs.get('class'), 'code': obs.get('code'),
                                       'offer_id': sel.get('offer_id'), 'operation': op,
                                       'next_state': sel.get('next_state')}
    for key in (f'{FORCED}:blood:direct', f'{FORCED}:rust:direct'):
        need(controls[key]['class'] == 'fault' and controls[key]['code'] == 'no-choice',
             'FORCED_DIRECT:' + key)
    for key in (f'{FORCED}:blood:review', f'{FORCED}:rust:review'):
        need(controls[key]['class'] == 'selection' and controls[key]['next_state'] == [1]
             and controls[key]['operation'] == {'op': 'ask', 'arg': 'review-only'},
             'FORCED_REVIEW:' + key)
    starved = dict(forced, tokens_left='0')
    for kind, mode in oracle.ARTIFACTS:
        key = f'{kind}:{mode}'
        adm, obs = run_cell(driver, profile, table[(kind, mode)], digests[key], starved, round_dir)
        need(adm.get('admitted') is True and obs.get('class') == 'fault' and obs.get('code') == 'no-choice',
             'STARVED_CONTROL:' + key)
        controls[f'starved:{key}'] = {'class': obs.get('class'), 'code': obs.get('code')}
    for kind, mode in oracle.ARTIFACTS:
        key = f'{kind}:{mode}'
        blob = bytearray(Path(table[(kind, mode)]).read_bytes())
        blob[-1] ^= 1
        bad = round_dir / f'tampered-{kind}-{mode}.wasm'
        bad.write_bytes(bytes(blob))
        adm, obs = run_cell(driver, profile, bad, digests[key], contract['inputs']['decision-01'], round_dir)
        need(adm.get('admitted') is False and adm.get('code') == 'ARTIFACT_DIGEST',
             'TAMPER_CODE:' + key)
        need(obs.get('call_started') is not True, 'TAMPER_CALL_STARTED:' + key)
        controls[f'tampered:{key}'] = {'code': adm.get('code')}
    need(not [v for v in controls.values() if v.get('failures')], 'A_CONTROLS')
    surfaces = {f'{k}:{m}': run_cell(driver, profile, table[(k, m)], digests[f'{k}:{m}'],
                                    contract['inputs']['decision-01'], round_dir)[0]['surface']
                for k, m in oracle.ARTIFACTS}
    need(all(s['imports'] == [] and s['exports'] == ['pgagent:harness/policy@0.1.0']
             for s in surfaces.values()), 'SURFACE_DRIFT')
    return {'cells': cells, 'controls': controls, 'selfcheck': selfcheck, 'cross_mode': cross,
            'hardcoded_offer_id_failures': hardcoded_failures,
            'artifact_digests': digests, 'contract_digest': oracle.contract_digest(contract),
            'host_fixture_verified': True}


def common_namespace(args, deps_path, host_rustc, wasm_tools):
    delivery = Path(args.delivery).resolve()
    return SimpleNamespace(
        pgembed_source=Path(args.pgembed_source).resolve(),
        native_install=Path(args.native_install).resolve(),
        policy_delivery=delivery,
        clang=Path(args.clang).resolve(),
        rustc=Path(host_rustc).resolve(),
        engine_deps=Path(deps_path).resolve(),
        wasm_tools=Path(wasm_tools).resolve(),
        blood_kit=Path(args.blood_kit).resolve(),
    )


def verify_built(built, ns):
    import test_claim_snapshot as k13
    manifest = json.loads((built / 'source-and-build.json').read_bytes())
    _b, _c, _s, leaves, pins, _tc = k13.inputs(ns)
    need(manifest['prerequisites'] == pins, 'BUILT_PREREQUISITES_DRIFT')
    for rel, expected in manifest['sources'].items():
        need(sha(ROOT / rel) == expected, 'BUILT_SOURCE_DRIFT:' + rel)
    for rel, expected in manifest['artifacts'].items():
        need(sha(built / rel) == expected, 'BUILT_ARTIFACT_DRIFT:' + rel)
    comp_manifest = json.loads((built / 'k17-component-manifest.json').read_bytes())
    for name, expected in comp_manifest['sender'].items():
        need(sha(built / name) == expected, 'BUILT_SENDER_DRIFT:' + name)
    return leaves, pins, manifest


def run_round_child(round_root, args):
    """One offline-sandboxed round: witness, A, fresh cluster B/C, clean stop."""
    import test_engine_admission as engine
    import test_schema_writer as k11

    signal_timeout = round_root / 'timedout'
    import signal

    def _sig(signum, _frame):
        signal_timeout.write_text('SIGTERM\n')
        raise OSError('ROUND_CHILD_SIGTERM')

    signal.signal(signal.SIGTERM, _sig)

    allowed = round_root / 'wit-allowed'
    allowed.mkdir(mode=0o700)
    denied = round_root.with_name(round_root.name + '-denied')
    denied.mkdir(mode=0o700, exist_ok=True)
    offline = k11.witness(allowed, denied)
    need(offline == {'inet_denials': 8, 'private_unix': True, 'outside_unix_denied': True},
         f'OFFLINE_WITNESS:{offline}')

    rust_lock = load_json(RUST_LOCK)
    engine_lock = load_json(ENGINE_LOCK)
    deps = Path(args.deps).resolve()
    delivery = Path(args.delivery).resolve()
    host_rustc = Path(args.host_rustc).resolve()
    wasm_tools = Path(args.wasm_tools).resolve()
    guest_rustc = Path(args.guest_rustc).resolve()
    tc = engine.toolchain(engine_lock, SimpleNamespace(
        rustc=host_rustc, deps=deps, delivery=delivery,
        current_delivery_sha256=None, historical_receipt=None))
    need(sha(host_rustc) == engine_lock['rustc_sha256'], 'HOST_RUSTC_DRIFT')
    need(sha(guest_rustc) == rust_lock['guest_rustc']['executable_sha256'], 'GUEST_RUSTC_DRIFT')

    out = {'status': 'pass', 'offline': offline, 'test_code_sha256': test_code_digests(), 'not_run': [
        'c17_differential', 'k1_9', 'k2_modes', 'delegation', 'revocation',
        'activation_replacement', 'durable_wait', 'send_window_sigkill',
        'pg_crash', 'backup_restore', 'real_provider', 'network']}

    wants_a = args.segment in ('a', 'all')
    wants_b = args.segment in ('b', 'all')
    wants_c = args.segment in ('c', 'all')

    if wants_a:
        rust_dir = build_rust(rust_lock, guest_rustc, wasm_tools, round_root / 'seg-a-rust')
        bpaths = blood_paths(engine_lock, delivery)
        table = {('blood', 'direct'): bpaths['direct'], ('blood', 'review'): bpaths['review'],
                 ('rust', 'direct'): rust_dir['direct'], ('rust', 'review'): rust_dir['review']}
        digests = {f'{k}:{m}': sha(p) for (k, m), p in table.items()}
        need(len(set(digests.values())) == 4, 'FOUR_ARTIFACTS_NOT_DISTINCT')
        profile_path = round_root / 'profile.json'
        profile_path.write_bytes((ROOT / PROFILE).read_bytes())
        driver, _w, _env = engine.stage_build(round_root / 'host', tc, ROOT / WIT, allow_fixture=True)
        host_d = sha(driver['fixture'])
        need(host_d == rust_lock['runner']['fixture_host_sha256'], 'HOST_DRIFT')
        out['a'] = segment_a(round_root, table, digests, oracle.load_contract(ROOT),
                             driver['fixture'], profile_path)

    if wants_b or wants_c:
        import k18_pg as pgmod
        cmod = None
        if wants_c:
            import k18_restart as cmod
        ns = common_namespace(args, deps, host_rustc, wasm_tools)
        built = Path(args.built).resolve()
        leaves, _pins, _manifest = verify_built(built, ns)
        bundle = ns.pgembed_source / 'src/pgembed/pginstall'
        artifacts = {('blood', 'direct'): blood_paths(engine_lock, delivery)['direct'].read_bytes(),
                     ('blood', 'review'): blood_paths(engine_lock, delivery)['review'].read_bytes()}
        for mode in ('direct', 'review'):
            comp = built / 'rust-guest' / f'{mode}.component.wasm'
            need(sha(comp) == rust_lock['artifacts'][mode]['component_sha256'], 'BUILT_RUST_DRIFT')
            artifacts[('rust', mode)] = comp.read_bytes()

        pg_dir = round_root / 'pg'
        pg_dir.mkdir(mode=0o700)
        cm = k11.cluster(pg_dir, bundle, ns.native_install)
        env = pgmod.RoundEnv(round_root, bundle, leaves, built)
        env.setup(cm)
        env.pg_data_dir = pg_dir / 'data'
        try:
            if wants_b:
                out['b'] = pgmod.run_b_segment(env, artifacts)
            if wants_c:
                out['c'] = cmod.run_c_segment(env, artifacts)
        finally:
            env.close_cm()
        # After clean cluster shutdown, prove prebuilt binaries never changed.
        verify_built(built, ns)

    (round_root / 'result.json').write_text(json.dumps(out, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'status': 'pass', 'round_root': str(round_root)}))
    return 0


def run_owned_child(argv, cwd, timeout_s, path_dirs=()):
    """Run a child with bounded time; TERM first so cluster() can stop PG cleanly."""
    clean_env = {
        'PATH': ':'.join(str(p) for p in path_dirs) + ':/usr/bin:/bin:/usr/sbin:/sbin',
        'LC_ALL': 'C', 'HOME': str(cwd), 'TMPDIR': str(cwd),
        'RUSTUP_AUTO_INSTALL': '0', 'CARGO_NET_OFFLINE': 'true',
        'GIT_NO_LAZY_FETCH': '1', 'GIT_ALLOW_PROTOCOL': '',
    }
    child = sp.Popen(argv, env=clean_env, cwd=str(cwd),
                     stdout=sp.PIPE, stderr=sp.PIPE)
    timed_out = False
    try:
        stdout, stderr = child.communicate(timeout=timeout_s)
    except sp.TimeoutExpired:
        timed_out = True
        child.terminate()
        try:
            stdout, stderr = child.communicate(timeout=40)
        except sp.TimeoutExpired as exc:
            raise ValueError('CHILD_SHUTDOWN_UNCONFIRMED') from exc
    (Path(cwd) / 'child.stdout').write_bytes(stdout)
    (Path(cwd) / 'child.stderr').write_bytes(stderr)
    if timed_out:
        raise ValueError('CHILD_TIMEOUT')
    return child.returncode, stdout, stderr


REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)


def parse_args(argv):
    home = REAL_HOME
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--segment', default='all', choices=['a', 'b', 'c', 'all'])
    p.add_argument('--rounds', type=int, default=2)
    p.add_argument('--guest-rustc', type=Path,
                   default=home / '.rustup/toolchains/1.100.0-aarch64-apple-darwin/bin/rustc')
    p.add_argument('--host-rustc', type=Path,
                   default=home / '.rustup/toolchains/1.99.1-aarch64-apple-darwin/bin/rustc')
    p.add_argument('--deps', type=Path,
                   default=home / 'Library/Caches/pg-agent/v30/wasmtime-inputs/wasmtime-52.0.1-78f68bff4b8befc3c/deps')
    p.add_argument('--delivery', type=Path,
                   default=home / 'Library/Caches/pg-agent/v30/vigoo-inputs/k02-delivery-965224086079fcef')
    p.add_argument('--wasm-tools', type=Path, default=Path('/opt/homebrew/bin/wasm-tools'))
    p.add_argument('--pgembed-source', type=Path, default=Path('/Volumes/develop/Projects/pgembed'))
    p.add_argument('--native-install', type=Path,
                   default=home / '.local/share/pg-agent/offline/v30-pgagent-blood-0.1.0-82b1898ebb5c7f86')
    p.add_argument('--blood-kit', type=Path,
                   default=home / '.local/share/pg-agent/offline/v30-vigoo-5c2edd8c3fb591af12fa96e59875c5dc6dc8fff5')
    p.add_argument('--clang', type=Path, default=Path('/opt/homebrew/opt/llvm/bin/clang'))
    p.add_argument('--scratch', type=Path, default=DEFAULT_SCRATCH)
    p.add_argument('--child-round', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--child-build', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--built', type=Path, default=None, help=argparse.SUPPRESS)
    p.add_argument('--args-json', type=Path, help=argparse.SUPPRESS)
    return p.parse_args(argv)


def _forward_args(args, args_file):
    argv = []
    for k, v in vars(args).items():
        if k in ('child_round', 'child_build', 'args_json') or v is None:
            continue
        argv.extend(['--' + k.replace('_', '-'), str(v)])
    args_file.write_text(json.dumps(argv), encoding='utf-8')
    return args_file


def main(argv):
    os.umask(0o077)
    args = parse_args(argv)
    import test_schema_writer as k11

    if args.child_build:
        build_dir = args.child_build
        if args.args_json:
            args = parse_args(json.loads(args.args_json.read_text()))
        os.environ['PATH'] = (f'{args.clang.resolve().parent}:{args.wasm_tools.resolve().parent}'
                             ':/usr/bin:/bin:/usr/sbin:/sbin')
        import test_review_batch as k17
        ns = common_namespace(args, args.deps, args.host_rustc, args.wasm_tools)
        build_dir.mkdir(mode=0o700)
        k17.build(ns, build_dir)
        rust_lock = load_json(RUST_LOCK)
        build_rust(rust_lock, args.guest_rustc.resolve(), args.wasm_tools.resolve(),
                   build_dir / 'rust-guest')
        print('BUILD_OK')
        return 0

    if args.child_round:
        if args.args_json:
            loaded = parse_args(json.loads(args.args_json.read_text()))
            return run_round_child(args.child_round, loaded)
        return run_round_child(args.child_round, args)

    rust_lock = load_json(RUST_LOCK)
    engine_lock = load_json(ENGINE_LOCK)
    need(sha(ROOT / 'v30/contracts/manifest.toml') == rust_lock['manifest_sha256'], 'MANIFEST_DRIFT')
    need(sha(ROOT / ENGINE_LOCK) == rust_lock['runner']['engine_lock_sha256'], 'ENGINE_LOCK_DRIFT')
    need(sha(ROOT / PROFILE) == rust_lock['runner']['profile_sha256'], 'PROFILE_DRIFT')
    need(sha(ROOT / WIT) == rust_lock['wit']['sha256'], 'WIT_DRIFT')
    need(sha(Path(args.guest_rustc).resolve()) == rust_lock['guest_rustc']['executable_sha256'],
         'GUEST_RUSTC_DRIFT')
    need(sha(Path(args.wasm_tools).resolve()) == rust_lock['wasm_tools']['executable_sha256'],
         'WASM_TOOLS_DRIFT')
    blood_paths(engine_lock, args.delivery)

    scratch = args.scratch.resolve()
    scratch.mkdir(parents=True, exist_ok=True, mode=0o700)
    import tempfile
    run_base = Path(tempfile.mkdtemp(prefix=f'k18-{args.segment}-', dir=scratch))
    need(run_base.is_dir(), 'RUN_BASE')

    os.environ['PATH'] = (f'{args.clang.resolve().parent}:{args.wasm_tools.resolve().parent}'
                         ':/usr/bin:/bin:/usr/sbin:/sbin')
    os.environ['RUSTUP_AUTO_INSTALL'] = '0'
    os.environ['CARGO_NET_OFFLINE'] = 'true'
    needs_bc = args.segment in ('b', 'c', 'all')
    built = run_base / 'built'
    args.built = built if needs_bc else run_base
    if needs_bc:
        args_file = _forward_args(args, run_base / 'build-args.json')
        built_argv = ['/usr/bin/sandbox-exec', '-p', '(version 1) (allow default) (deny network*)',
                      sys.executable, '-B', str(Path(__file__).resolve()),
                      '--child-build', str(built), '--args-json', str(args_file)]
        rc, _so, se = run_owned_child(built_argv, run_base, 1200,
                                          (args.clang.resolve().parent, args.wasm_tools.resolve().parent))
        need(rc == 0, 'BUILD_CHILD_FAILED:' + se.decode('utf-8', 'replace')[-400:])

    rounds_out = []
    expected_tc = test_code_digests()
    for r in range(1, args.rounds + 1):
        need(test_code_digests() == expected_tc, 'TEST_CODE_CHANGED_BEFORE_ROUND')
        round_root = run_base / f'round-{r}'
        round_root.mkdir(mode=0o700)
        args_file = _forward_args(args, round_root / 'args.json')
        profile = round_root / 'offline.sb'
        profile.write_text(k11.offline_profile(round_root), encoding='utf-8')
        child_argv = [k11.SANDBOX, '-f', str(profile), sys.executable, '-B',
                      str(Path(__file__).resolve()), '--child-round', str(round_root),
                      '--args-json', str(args_file)]
        rc, _so, se = run_owned_child(child_argv, round_root, 1800 if needs_bc else 600,
                                      (args.clang.resolve().parent, args.wasm_tools.resolve().parent))
        result_file = round_root / 'result.json'
        need(rc == 0 and result_file.is_file(),
             f'ROUND_{r}_FAILED:rc={rc}:' + se.decode('utf-8', 'replace')[-800:])
        data = json.loads(result_file.read_text())
        need(data.get('status') == 'pass', f'ROUND_{r}_STATUS')
        need(data.get('test_code_sha256') == expected_tc, f'TEST_CODE_HASH_MISMATCH_ROUND:{r}')
        data.pop('not_run', None)
        rounds_out.append(data)

    need(test_code_digests() == expected_tc, 'TEST_CODE_CHANGED_DURING_GATE')
    base = rounds_out[0]
    for idx, other in enumerate(rounds_out[1:], start=2):
        need(base == other, f'SEMANTIC_ROUND_DRIFT:round={idx}')
    need(len(rounds_out) >= 1 and args.rounds >= 1, 'NO_ROUNDS')

    summary = {
        'status': 'pass', 'schema': 'v30-k1-8-cross-language-v1', 'segment': args.segment,
        'rounds': args.rounds, 'rounds_identical': True,
        'offline': base['offline'],
        'a_summary': ({'cells': len(base['a']['cells']),
                       'controls': len(base['a']['controls']),
                       'selfcheck': base['a']['selfcheck'],
                       'cross_mode': base['a']['cross_mode'],
                       'hardcoded_offer_id_failures': base['a']['hardcoded_offer_id_failures']} if 'a' in base else 'not_run'),
        'b_summary': ({'matrix_outcomes': {k: v['outcome'] for k, v in base['b']['matrix'].items()},
                       'denials': {k: v['outcome'] for k, v in base['b']['review_denial'].items()},
                       'negative_cases': len(base['b']['negatives'])} if 'b' in base else 'not_run'),
        'c_summary': ({'scenarios': len(base['c']['scenarios']),
                       'postmaster_survived_all': base['c']['postmaster_survived_all']}
                      if 'c' in base else 'not_run'),
        'not_run': ['c17_differential', 'k1_9', 'k2_modes', 'delegation', 'revocation',
                    'activation_replacement', 'durable_wait', 'send_window_sigkill',
                    'pg_crash', 'backup_restore', 'real_provider', 'network'],
        'evidence_root': str(run_base),
        'test_code_sha256': base['test_code_sha256'],
        'rounds_result_sha256': hashlib.sha256(canonical(base)).hexdigest(),
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, KeyError, OSError, sp.SubprocessError) as exc:
        import traceback
        print(json.dumps({'status': 'fail', 'error': str(exc)[:1500],
                          'trace': traceback.format_exc()[-1800:]}), file=sys.stderr, flush=True)
        sys.exit(2)
