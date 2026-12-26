"""A4 owned duplex driver runner. This module never starts PostgreSQL itself.

The coordinator must assign the sole PG owner before a separate fixture batch.
No select+readline, blocking final read, unbounded frame, or inherited-pipe wait.
The transport retains partial stdout/stderr on every failure. JSONL framing is a
harness protocol, unrelated to the streaming PostgreSQL frame observer.
"""
from dataclasses import dataclass
from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import re
import subprocess
import time

from v25.harness.common import ContractError


class DriverFailure(RuntimeError):
    pass


def require(value, reason):
    if not value:
        raise DriverFailure(reason)


def private_open(path):
    path = Path(path)
    require(path.parent.is_dir() and not path.parent.is_symlink(), 'a4_evidence_parent')
    require(path.parent.stat().st_mode & 0o7777 == 0o700, 'a4_evidence_parent_mode')
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    require(os.fstat(fd).st_mode & 0o7777 == 0o600, 'a4_evidence_file_mode')
    return os.fdopen(fd, 'wb', buffering=0)


def group_exists(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False


@dataclass(frozen=True)
class Limits:
    total_seconds: float = 1800.0
    frame_seconds: float = 15.0
    cleanup_seconds: float = 3.0
    frame_bytes: int = 16 * 1024 * 1024
    stdout_bytes: int = 512 * 1024 * 1024
    stderr_bytes: int = 8 * 1024 * 1024
    outbound_bytes: int = 16 * 1024 * 1024

    def check(self):
        require(all(isinstance(x, (float, int)) and not isinstance(x, bool) and 0 < x < float('inf')
                    for x in (self.total_seconds, self.frame_seconds, self.cleanup_seconds)), 'a4_deadline_profile')
        require(all(type(x) is int and x > 0 for x in
                    (self.frame_bytes, self.stdout_bytes, self.stderr_bytes, self.outbound_bytes)), 'a4_byte_profile')


@contextmanager
def callback_limit(deadline):
    """Main-thread Python callback budget, additional to async libpq deadlines.

    No worker/query thread survives timeout. Database calls themselves use the
    nonblocking facade and close their connection on interruption.
    """
    previous=signal.getsignal(signal.SIGALRM)
    timer=signal.getitimer(signal.ITIMER_REAL)
    require(timer==(0.0,0.0),'a4_callback_nested_alarm')
    def expired(*_):raise DriverFailure('a4_driver_callback_deadline')
    signal.signal(signal.SIGALRM,expired)
    try:
        require(time.monotonic()<deadline,'a4_driver_callback_deadline')
        signal.setitimer(signal.ITIMER_REAL,deadline-time.monotonic())
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,previous)


class DuplexDriver:
    """Single-use subprocess owner; on_event returns the exact next ACK bytes.

    Caller supplies an already approved environment and exact executable path.
    No shell, no ambient environment merge, no PG/provider variable forwarding.
    Callback alarms bound local Python work; injected async DB facades share
    the remaining absolute frame/total budget and close on interruption. No
    thread owns a timed-out query, and activity never resets an active budget.
    """
    def __init__(self, argv, *, cwd, env, evidence, limits=Limits(), protocol_prefix=b'', libtest=False,
                 store=None, sentinels=(), callback_deadline=None):
        limits.check()
        self.argv = [str(x) for x in argv]
        self.cwd, self.env = str(cwd), dict(env)
        self.evidence, self.limits = Path(evidence), limits
        self.protocol_prefix, self.libtest = protocol_prefix, libtest
        self.libtest_summary = False
        self.cleanup_deadline = None
        self.process = None
        self.events = []
        self.counts = {'stdout': 0, 'stderr': 0}
        self.digests = {k: hashlib.sha256() for k in self.counts}
        self.observed = dict(self.counts)
        self._sinks = {}
        self._buffers = {k: bytearray() for k in self.counts}
        self.store, self.sentinels = store, tuple(sentinels)
        self._sentinel_tails = {k: b'' for k in self.counts}
        self._sentinel_window = max((len(s) for s in self.sentinels), default=1)-1
        self.callback_deadline = callback_deadline
        self.poisoned = False
        self.groupgone = False
        self.returncode = None
        self.cleanup_errors = []
        self.cleanup_observations = []
        self.launch = None
        self._used = False

    def _capture(self, name, chunk):
        self.observed[name] += len(chunk)
        bound = self.limits.stdout_bytes if name == 'stdout' else self.limits.stderr_bytes
        kept = chunk[:max(0, bound-self.counts[name])]
        if self.poisoned:
            return False
        seen=self._sentinel_tails[name]+chunk
        self._sentinel_tails[name]=seen[-self._sentinel_window:] if self._sentinel_window else b''
        self._buffers[name].extend(kept)
        self.counts[name] += len(kept)
        # Nothing reaches either output file before the complete bounded capture
        # passes the unchanged scanner. Whole-stream scanning covers arbitrary
        # chunk/frame boundaries; no finite regex suffix assumption is made.
        if any(s and s in seen for s in self.sentinels):
            self._poison()
            raise DriverFailure('a4_driver_secret')
        return self.observed[name] <= bound

    def _poison(self):
        self.poisoned = True
        if self.store is not None:
            self.store.poisoned = True

    def _flush_safe(self):
        from v25.harness.common import scan_secrets
        try:
            for raw in self._buffers.values():
                scan_secrets(raw, sentinels=self.sentinels)
        except BaseException:
            self._poison()
            raise DriverFailure('a4_driver_secret') from None
        for name, raw in self._buffers.items():
            self._sinks[name].write(raw)
            self.digests[name].update(raw)

    def _drain_cleanup(self):
        # Cleanup retains available terminal bytes without readline/read-to-EOF.
        # Both pipes get service, bounded by time AND bytes even for a flooder.
        end = time.monotonic()+min(0.1, self.limits.cleanup_seconds)
        budget = 1024*1024
        while budget > 0 and time.monotonic() < end:
            progress = False
            for name in ('stdout', 'stderr'):
                pipe = getattr(self.process, name)
                try:
                    chunk = os.read(pipe.fileno(), min(65536, budget))
                except (BlockingIOError, OSError):
                    continue
                if chunk:
                    budget -= len(chunk); progress = True
                    try: self._capture(name, chunk)
                    except DriverFailure:
                        # Poison does not interrupt TERM/KILL/reap ownership.
                        if not self.poisoned: raise
            if not progress:
                break

    def _group_alive(self):
        pgid = self.process.pid
        try:
            os.killpg(pgid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError as error:
            # macOS teardown can deny signal(0). EPERM proves neither absence
            # nor success. Retain it and use a separate bounded OS observation.
            observation = {'operation':'killpg0','errno':error.errno,'leader_pid':pgid,
                'leader_reaped':self.process.poll() is not None}
            try:
                ps = self._ps_observation()
                members=[]
                for line in ps.stdout.splitlines():
                    parts=line.split(None,2)
                    if len(parts)>=2 and parts[0].isdigit() and int(parts[0])==pgid:
                        members.append({'pgid':int(parts[0]),'pid':int(parts[1]),'image':parts[2].decode('utf-8','replace') if len(parts)>2 else ''})
                observation.update(ps_exit=ps.returncode, members=members,
                    ps_stdout_sha256=hashlib.sha256(ps.stdout).hexdigest(), ps_stdout_size=len(ps.stdout),
                    ps_stderr_sha256=hashlib.sha256(ps.stderr).hexdigest(), ps_stderr_size=len(ps.stderr))
                self.cleanup_observations.append(observation)
                if ps.returncode==0 and self.process.poll() is not None:
                    return bool(members)
            except Exception as secondary:
                observation.update(error=type(secondary).__name__)
                self.cleanup_observations.append(observation)
            return None

    def _ps_observation(self):
        # Independent process-table observation with bounded dual pipes. This
        # trusted system helper gets only the remaining cleanup budget.
        from types import SimpleNamespace
        tool=Path('/bin/ps'); before=hashlib.sha256(tool.read_bytes()).hexdigest()
        deadline=min(self.cleanup_deadline,time.monotonic()+0.5)
        require(time.monotonic()<deadline,'a4_cleanup_ps_deadline')
        process=subprocess.Popen([str(tool),'-axo','pgid=,pid=,comm='],stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={'PATH':'/usr/bin:/bin'},close_fds=True)
        captured={'stdout':bytearray(),'stderr':bytearray()}
        try:
            with selectors.DefaultSelector() as selector:
                for name in captured:
                    pipe=getattr(process,name);os.set_blocking(pipe.fileno(),False);selector.register(pipe,selectors.EVENT_READ,name)
                while selector.get_map():
                    require(time.monotonic()<deadline,'a4_cleanup_ps_deadline')
                    for key,_ in selector.select(max(0,deadline-time.monotonic())):
                        try: chunk=os.read(key.fd,65536)
                        except BlockingIOError: continue
                        if not chunk: selector.unregister(key.fileobj);continue
                        captured[key.data].extend(chunk)
                        require(len(captured[key.data])<=(1024*1024 if key.data=='stdout' else 65536),'a4_cleanup_ps_bound')
            process.wait(timeout=max(0.001,deadline-time.monotonic()))
            require(before==hashlib.sha256(tool.read_bytes()).hexdigest(),'a4_cleanup_ps_tool_drift')
            self.cleanup_observations.append({'operation':'ps_tool','path':str(tool),'sha256_before':before,'sha256_after':before,'pid':process.pid,'exit':process.returncode})
            return SimpleNamespace(returncode=process.returncode,**{k:bytes(v) for k,v in captured.items()})
        finally:
            if process.poll() is None: process.kill()
            try: process.wait(timeout=max(0.001,self.cleanup_deadline-time.monotonic()))
            except subprocess.TimeoutExpired: self.cleanup_errors.append({'operation':'ps_reap','reason':'deadline','pid':process.pid})
            process.stdout.close();process.stderr.close()

    def _cleanup(self):
        self.cleanup_deadline=time.monotonic()+3*self.limits.cleanup_seconds
        process = self.process
        if process is None:
            self.groupgone = True
            return
        # Also protect failure paths before launch metadata has been written.
        for pipe in (process.stdin, process.stdout, process.stderr):
            if pipe is not None:
                try: os.set_blocking(pipe.fileno(), False)
                except OSError as error: self.cleanup_errors.append({'operation':'nonblocking','errno':error.errno})
        for sig in (signal.SIGTERM, signal.SIGKILL):
            alive = self._group_alive()
            if alive is not False:
                try:
                    os.killpg(process.pid, sig)
                except ProcessLookupError:
                    pass
                except OSError as error:
                    self.cleanup_errors.append({'operation':'killpg','signal':sig,'errno':error.errno})
            deadline = min(self.cleanup_deadline,time.monotonic() + self.limits.cleanup_seconds)
            absent = 0
            while time.monotonic() < deadline:
                self._drain_cleanup(); process.poll()
                alive = self._group_alive()
                absent = absent+1 if alive is False and process.poll() is not None else 0
                if absent>=2:
                    self.groupgone = True
                    break
                time.sleep(min(0.02, max(0, deadline - time.monotonic())))
            if self.groupgone:
                break
        try:
            process.wait(timeout=max(0.001,self.cleanup_deadline-time.monotonic()))
        except subprocess.TimeoutExpired:
            self.cleanup_errors.append({'operation':'wait','reason':'deadline'})
        self._drain_cleanup()
        self.returncode = process.poll()
        if not self.groupgone and time.monotonic()<self.cleanup_deadline:
            self.groupgone = self._group_alive() is False and process.poll() is not None
        for pipe in (process.stdin, process.stdout, process.stderr):
            if pipe is not None:
                try: pipe.close()
                except OSError as error: self.cleanup_errors.append({'operation':'pipe_close','errno':error.errno})

    def _record_launch(self):
        with private_open(self.evidence/'launch.json') as launch:
            launch.write(json.dumps(self.launch,sort_keys=True).encode()+b'\n')

    def run(self, bootstrap, on_event):
        require(not self._used, 'a4_driver_reuse')
        self._used = True
        require(type(bootstrap) is bytes and len(bootstrap) <= self.limits.outbound_bytes, 'a4_bootstrap_bound')
        require(self.evidence.is_dir() and self.evidence.stat().st_mode & 0o7777 == 0o700, 'a4_evidence_root')
        start = time.monotonic()
        end = start + self.limits.total_seconds
        edge = min(end, start + self.limits.frame_seconds)
        pending, frame = bytearray(bootstrap), bytearray()
        error = None
        with private_open(self.evidence/'stdout') as stdout, private_open(self.evidence/'stderr') as stderr:
            self._sinks = {'stdout': stdout, 'stderr': stderr}
            try:
                self.process = subprocess.Popen(self.argv, cwd=self.cwd, env=self.env, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, bufsize=0, close_fds=True)
                p = self.process
                self.launch = {'leader_pid':p.pid,'pgid':p.pid,'start_monotonic_ns':time.monotonic_ns()}
                for pipe in (p.stdin, p.stdout, p.stderr):
                    os.set_blocking(pipe.fileno(), False)
                executable = Path(self.argv[0]).resolve()
                self.launch.update({
                    'executable':str(executable),'executable_size':executable.stat().st_size,
                    'executable_sha256':hashlib.sha256(executable.read_bytes()).hexdigest(),
                    'argv_sha256':hashlib.sha256(json.dumps(self.argv,separators=(',',':')).encode()).hexdigest()})
                self._record_launch()
                for pipe in (p.stdin, p.stdout, p.stderr):
                    os.set_blocking(pipe.fileno(), False)
                with selectors.DefaultSelector() as selector:
                    selector.register(p.stdout, selectors.EVENT_READ, 'stdout')
                    selector.register(p.stderr, selectors.EVENT_READ, 'stderr')
                    if pending:
                        selector.register(p.stdin, selectors.EVENT_WRITE, 'stdin')
                    while selector.get_map():
                        now = time.monotonic()
                        require(now < end, 'a4_driver_total_deadline')
                        require(now < edge, 'a4_driver_frame_deadline')
                        for key, _ in selector.select(min(end, edge) - now):
                            if key.data == 'stdin':
                                try:
                                    written = os.write(key.fd, pending)
                                except BlockingIOError:
                                    continue
                                except BrokenPipeError:
                                    raise DriverFailure('a4_driver_broken_pipe') from None
                                require(written > 0, 'a4_driver_zero_write')
                                del pending[:written]
                                if not pending:
                                    selector.unregister(p.stdin)
                                continue
                            try:
                                chunk = os.read(key.fd, 65536)
                            except BlockingIOError:
                                continue
                            if not chunk:
                                selector.unregister(key.fileobj)
                                if key.data == 'stdout':
                                    require(not frame, 'a4_driver_truncated_frame')
                                continue
                            name = key.data
                            require(self._capture(name, chunk), 'a4_driver_'+name+'_bound')
                            if name == 'stderr':
                                continue  # Drain independently even with a partial stdout frame.
                            frame.extend(chunk)
                            while b'\n' in frame:
                                at = frame.index(b'\n')
                                require(at <= self.limits.frame_bytes, 'a4_driver_frame_bound')
                                raw = bytes(frame[:at]); del frame[:at+1]
                                require(time.monotonic() < min(end, edge), 'a4_driver_event_deadline')
                                if self.protocol_prefix and not raw.startswith(self.protocol_prefix):
                                    noise=raw.decode('ascii','strict')
                                    allowed=(noise in ('','running 1 test','.') or re.fullmatch(r'test result: ok\. 1 passed; 0 failed; 0 ignored; 0 measured; 6 filtered out; finished in [0-9.]+s',noise))
                                    require(self.libtest and allowed,'a4_driver_unframed_stdout')
                                    if noise.startswith('test result:'): self.libtest_summary=True
                                    continue
                                event = json.loads(raw[len(self.protocol_prefix):])
                                require(isinstance(event, dict), 'a4_driver_event_object')
                                if self.callback_deadline is not None:
                                    # Leave a small part of the same absolute
                                    # budget for ACK validation/serialization.
                                    self.callback_deadline(min(end, edge)-0.01)
                                with callback_limit(min(end,edge)):
                                    ack = on_event(event)
                                require(time.monotonic() < min(end, edge), 'a4_driver_ack_deadline')
                                require(ack is None or type(ack) is bytes, 'a4_driver_ack_type')
                                self.events.append({'index': len(self.events), 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
                                if ack:
                                    pending.extend(ack)
                                    require(len(pending) <= self.limits.outbound_bytes, 'a4_driver_ack_bound')
                                    if p.stdin.fileno() not in selector.get_map():
                                        selector.register(p.stdin, selectors.EVENT_WRITE, 'stdin')
                                edge = min(end, time.monotonic() + self.limits.frame_seconds)
                            require(len(frame) <= self.limits.frame_bytes, 'a4_driver_frame_bound')
                    require(not pending, 'a4_driver_unwritten_ack')
                require(time.monotonic() < end, 'a4_driver_wait_deadline')
                p.wait(timeout=max(0.001, end-time.monotonic()))
                self.returncode = p.returncode
                require(not self.libtest or self.libtest_summary,'a4_driver_libtest_summary')
            except BaseException as exc:
                error = exc
            finally:
                try:
                    self._cleanup()
                except BaseException as cleanup:
                    self.groupgone=False
                    self.cleanup_errors.append({'operation':'cleanup','error':type(cleanup).__name__,'errno':getattr(cleanup,'errno',None),'reason':str(cleanup) if isinstance(cleanup,DriverFailure) else 'a4_cleanup_exception'})
            if not self.poisoned:
                try: self._flush_safe()
                except DriverFailure as secret: error = secret
        if self.poisoned:
            # No command/receipt or further evidence write is allowed. The
            # launch identity already retained before output remains available.
            raise DriverFailure('a4_driver_secret') from None
        result = {'argv': self.argv, 'cwd': self.cwd, 'environment_names': sorted(self.env),
            'returncode': self.returncode, 'groupgone': self.groupgone, 'events': self.events,
            'launch':self.launch,'cleanup_errors':self.cleanup_errors,'cleanup_observations':self.cleanup_observations,
            'logs': {k: {'size': self.counts[k], 'sha256': self.digests[k].hexdigest(), 'observed_bytes': self.observed[k], 'truncated': self.observed[k] > self.counts[k]} for k in self.counts},
            'duration_seconds': time.monotonic()-start,
            'error': type(error).__name__ if error else None,
            'reason': str(error) if isinstance(error, (DriverFailure, ContractError)) else ('a4_driver_exception' if error else None)}
        with private_open(self.evidence/'command.json') as out:
            out.write(json.dumps(result, sort_keys=True, separators=(',', ':')).encode()+b'\n')
        if not self.groupgone:
            raise DriverFailure('a4_driver_group_not_gone') from error
        if self.cleanup_errors:
            raise DriverFailure('a4_driver_cleanup_error') from error
        if error:
            raise error
        require(self.returncode == 0, 'a4_driver_exit')
        return result


def audit_idle(rows, traces):
    """Independent fixture rows, correlated to the ORIGINAL two product PIDs.

    This is deliberately no connection opener and no product qualification.
    Expected row keys are pid/usename/state/xact_start; caller queries a fixed
    fixture-only pg_stat_activity SELECT after receiving the matching event.
    """
    require(len(traces) == 2 and traces[0]['pid'] != traces[1]['pid'], 'a4_audit_product_pids')
    require(len(rows) == 2 and len({r['pid'] for r in rows}) == 2, 'a4_audit_row_set')
    by_pid = {r['pid']: r for r in rows}
    require(set(by_pid) == {t['pid'] for t in traces}, 'a4_audit_pid_binding')
    for trace in traces:
        row = by_pid[trace['pid']]
        require(row['usename'] == trace['user'], 'a4_audit_login')
        require(row['state'] == 'idle' and row['xact_start'] is None, 'a4_audit_not_idle')
        require(type(trace.get('rfq')) is int and trace['rfq'] > 0 and type(trace.get('operation')) is int
            and trace['operation'] > 0 and type(trace.get('driver_polls')) is int and trace['driver_polls'] > 0,
            'a4_audit_missing_local_trace')
        require(trace.get('completed') is True and trace.get('status') == 'I', 'a4_audit_missing_consumption')
        require(trace.get('driver_terminal') == 'Running', 'a4_audit_driver_terminal')
    return True
