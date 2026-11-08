"""Differential Python Decimal and bigdecimal pricing candidate probe."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP, getcontext
import json
from pathlib import Path
import shutil
import tempfile

from v25.harness.common import ROOT, EvidenceStore, Result, clean_env, sha256
from v25.harness.network_guard import guarded_command
from v15.provider.pricing import compute_cost

FIXTURE = Path(__file__).resolve().parents[1] / 'tests/fixtures/decimal_pricing.rs'
QUANTUM = Decimal('0.000000000001')
OFF_PEAK = datetime(2026, 9, 28, 13, 0, tzinfo=timezone.utc)
PEAK = datetime(2026, 9, 28, 2, 0, tzinfo=timezone.utc)


def _quantize_expected(value: str) -> str:
    try:
        return str(Decimal(value).quantize(QUANTUM, rounding=ROUND_HALF_UP))
    except Exception as exc:
        return 'ERR:' + type(exc).__name__


def _price_expected(miss: str, hit: str, output: str, peak: bool) -> str:
    try:
        return str(compute_cost(
            'deepseek-flash', prompt_cache_miss_tokens=int(miss),
            prompt_cache_hit_tokens=int(hit), completion_tokens=int(output),
            at=PEAK if peak else OFF_PEAK,
        ))
    except Exception as exc:
        return 'ERR:' + type(exc).__name__


def vectors() -> tuple[list[dict], str]:
    quantize_inputs = [
        '0', '-0', '0.0000000000004', '0.0000000000005', '-0.0000000000005',
        '0.0000000000004999999999999999', '0.0000000000005000000000000001',
        '0.000000000001', '-0.0000000000015', '0.000000100000', '0.000001000000',
        '0.0000009999994', '1.0000000000005', '-1.0000000000005',
        '1.234567890123456789012345678901', '9999999999999999.9999999999994',
        '9999999999999999.9999999999995', '9999999999999999999999999999',
        '1E+100', '1E-100', '-1E-100',
    ]
    price_inputs = [
        ('0', '0', '0', False), ('1', '0', '0', False), ('0', '1', '0', False),
        ('0', '0', '1', False), ('1', '0', '0', True), ('0', '1', '0', True),
        ('0', '0', '1', True), ('1000000', '0', '0', False),
        ('1000000', '1000000', '1000000', False),
        ('1000000', '1000000', '1000000', True),
        ('999999', '999999', '999999', False), ('999999', '999999', '999999', True),
        ('9999999999999999999999999999', '0', '0', False),
        ('99999999999999999999999999999', '0', '0', False),
        ('12345678901234567890', '98765432109876543210', '55555555555555555555', True),
    ]
    rows = []
    lines = []
    for value in quantize_inputs:
        expected = _quantize_expected(value)
        rows.append(dict(id=f'quantize-{len(rows):02d}', kind='quantize', input=value,
                         expected=expected, status='error' if expected.startswith('ERR:') else 'accepted',
                         origin='spec'))
        lines.append(f'Q|{value}')
    for miss, hit, output, peak in price_inputs:
        expected = _price_expected(miss, hit, output, peak)
        rows.append(dict(id=f'price-{len(rows):02d}', kind='price',
                         input=dict(miss=miss, hit=hit, output=output, peak=peak),
                         expected=expected, status='error' if expected.startswith('ERR:') else 'accepted',
                         origin='observed'))
        lines.append(f'P|{miss}|{hit}|{output}|{str(peak).lower()}')
    return rows, '\n'.join(lines) + '\n'


def probe_decimal(store: EvidenceStore, prepared_cargo_home) -> tuple[Result, dict]:
    from v25.harness.probes import bounded_command

    result = Result()
    rows, case_text = vectors()
    source = FIXTURE.read_bytes()
    vector_document = dict(format='v25-decimal-golden', v=1,
                           python=dict(prec=getcontext().prec, rounding=getcontext().rounding,
                                       Emin=getcontext().Emin, Emax=getcontext().Emax),
                           candidate=dict(package='bigdecimal', version='0.4.11',
                                          operation_context=dict(prec=28, rounding='HalfEven'),
                                          quantize=dict(scale=12, rounding='HalfUp')),
                           fixture_sha256=sha256(source), cases=rows)
    store.write('decimal/vectors.json', vector_document)
    store.write('decimal/main.rs', source, raw=True)
    store.write('decimal/cases.txt', case_text.encode(), raw=True)
    environment = clean_env()
    environment.update(RUSTUP_AUTO_INSTALL='0', RUSTUP_TOOLCHAIN='1.96.0',
                       CARGO_NET_OFFLINE='true', CARGO_HOME=str(Path(prepared_cargo_home).resolve()))
    rustup = shutil.which('rustup')
    if not rustup:
        result.missing('rustup_absent')
        return result, dict(status='UNVERIFIED')
    selected = bounded_command([rustup, 'which', '--toolchain', '1.96.0', 'cargo'],
                               environment, store=store)
    if selected['exit']:
        result.missing('rust_1_96_0_absent')
        return result, dict(status='UNVERIFIED')
    cargo = selected['stdout'].strip()
    with tempfile.TemporaryDirectory(prefix='v25-decimal-probe-') as directory:
        crate = Path(directory).resolve()
        (crate / 'src').mkdir()
        (crate / 'Cargo.toml').write_text(
            '[package]\nname = "v25-m0-decimal-probe"\nversion = "0.0.0"\n'
            'edition = "2024"\n[dependencies]\n'
            'bigdecimal = { version = "=0.4.11", default-features = false, features = ["std"] }\n')
        (crate / 'src/main.rs').write_bytes(source)
        (crate / 'src/cases.txt').write_text(case_text)
        for name, step in (('generate', ['generate-lockfile', '--offline']),
                           ('run', ['run', '--locked', '--offline'])):
            guarded = guarded_command([cargo, *step], environment)
            execution = bounded_command(guarded.argv, guarded.environment, cwd=crate,
                                        timeout=180, store=store)
            store.write(f'decimal/{name}.json', execution)
            if execution['timeout'] or execution['exit']:
                result.fail('decimal_' + name + '_failed')
                break
            if name == 'generate':
                import tomllib
                approved = tomllib.loads((ROOT / 'v25/gate/rust_probe_lock.txt').read_text())['package']
                generated = tomllib.loads((crate / 'Cargo.lock').read_text())['package']
                external = lambda p: (p['name'], p['version'], p.get('source'), p.get('checksum'))
                allowed = {external(p) for p in approved if p.get('source')}
                if any(external(p) not in allowed for p in generated if p.get('source')):
                    result.fail('decimal_unapproved_dependency')
                    break
            if name == 'run':
                actual = execution['stdout'].splitlines()
                expected = []
                for line in case_text.splitlines():
                    fields = line.split('|')
                    if fields[0] == 'Q':
                        expected.append(f"Q|{fields[1]}|{_quantize_expected(fields[1])}")
                    else:
                        expected.append(line + '|' + _price_expected(
                            fields[1], fields[2], fields[3], fields[4] == 'true'))
                if actual != expected:
                    result.fail('decimal_differential_mismatch')
                    differences = [dict(index=index, expected=expected[index] if index < len(expected) else None,
                                        actual=actual[index] if index < len(actual) else None)
                                   for index in range(max(len(actual), len(expected)))
                                   if index >= len(actual) or index >= len(expected)
                                   or actual[index] != expected[index]]
                    store.write('decimal/differences.json', differences)
        lock = crate / 'Cargo.lock'
        if lock.exists():
            store.write('decimal/Cargo.lock', lock.read_bytes(), raw=True)
    report = dict(format='v25-decimal-probe', v=1, status=result.status.name,
                  case_count=len(rows), mismatch_count=len(result.errors),
                  candidate='bigdecimal-0.4.11', result=result.as_dict())
    store.write('decimal/report.json', report)
    return result, report
