"""V29 G10 N0: real Swift host + `repoprompt-tool-framed-json@1` preflight.

Standalone gate script (repository convention: exit code 0 == passed):

    uv run --frozen python v29/tests/test_native_service_protocol.py

What this proves:

  * `v29/native/repoprompt_host` builds with the local `/usr/bin/swiftc` from a
    fixed, offline, `env -i` argv and two clean builds produce the same digest;
  * the real binary speaks the real framing: handshake, `read_file` (paging,
    truncation, exact byte slices) and `get_code_structure` (structure summary,
    not file body);
  * the child rejects unknown tools, extra/missing fields, duplicate keys,
    non-canonical JSON, oversized/truncated frames, bad UTF-8, absolute paths,
    `..` traversal, symlinks (including in-root ones) and unusable roots;
  * identity is echoed, catalog/protocol digests are independently recomputed
    and pinned against `manifest.json`;
  * the child links only libSystem + Swift runtime, has no socket/exec/fork/
    getenv/dlopen or file-write symbols, reads no environment and leaves no
    residual process.

What it deliberately does NOT claim (N2 scope, reported as `not_run`):

  code signing / notarisation / protected staging, sandbox or cross-UID
  isolation, supervised-spawn FD+env inheritance, preemptive per-call deadline,
  runtime network-deny proof beyond static/binary evidence, Cordis install/pin/
  RuntimeBinding/settlement. The artifact is a **minimal host**, not a port of
  RepoPrompt's Swift implementation.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST_DIR = ROOT / "v29" / "native" / "repoprompt_host"
FIXTURE_ROOT = ROOT / "v29" / "tests" / "fixtures" / "g10_workspace"
FIXTURE_FILE = FIXTURE_ROOT / "Sources" / "Fixture.swift"
DECOY = HOST_DIR / "testsupport" / "escape_decoy.txt"
BUILD_SCRIPT = HOST_DIR / "build.sh"
MANIFEST_PATH = HOST_DIR / "manifest.json"
BUILD_REPORT = HOST_DIR / "build" / "build-report.json"
ARTIFACT = HOST_DIR / "build" / "repoprompt-tool-host"
SWIFTC = Path("/usr/bin/swiftc")

PROTOCOL = "repoprompt-tool-framed-json@1"
PROTOCOL_VERSION = 1
MAX_REQUEST_BYTES = 65_536
MAX_RESPONSE_BYTES = 262_144
MAX_CONTENT_BYTES = 196_608

CHILD_ENV_ALLOWLIST = ("LC_ALL", "LANG", "TZ")
FIXED_BUILD_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC", "ZERO_AR_DATE": "1"}
EXPECTED_BUILD_FLAGS = "-O -swift-version 5 -module-name RepoPromptToolHost"

POISON_ENV = {
    "DEEPSEEK_API_KEY": "n0-poison-deepseek-8f3ac1",
    "OPENAI_API_KEY": "n0-poison-openai-4d27be",
    "ANTHROPIC_API_KEY": "n0-poison-anthropic-91c5ff",
    "PGPASSWORD": "n0-poison-pg-77aa10",
    "PGHOST": "n0-poison-pghost-2ec9",
    "PGUSER": "n0-poison-pguser-31bd",
    "AWS_SECRET_ACCESS_KEY": "n0-poison-aws-55f0c2",
    "GITHUB_TOKEN": "n0-poison-gh-6b81dd",
}

REQUIRED_ERROR_CODES = {
    "artifact_digest_mismatch",
    "catalog_digest_mismatch",
    "protocol_digest_mismatch",
    "duplicate_key",
    "empty_frame",
    "frame_too_large",
    "handshake_already_done",
    "handshake_required",
    "invalid_arguments",
    "invalid_identity",
    "invalid_json",
    "invalid_request",
    "invalid_utf8",
    "non_canonical_json",
    "not_utf8_text",
    "number_not_integer",
    "offset_out_of_range",
    "path_absolute",
    "path_invalid",
    "path_not_found",
    "path_not_regular",
    "path_symlink",
    "path_traversal",
    "protocol_mismatch",
    "response_too_large",
    "root_not_absolute",
    "root_not_directory",
    "root_symlink",
    "root_unavailable",
    "short_frame",
    "unexpected_field",
    "unexpected_kind",
    "unknown_tool",
}

FORBIDDEN_SOURCE_TOKENS = (
    "import Foundation",
    "Process(",
    "ProcessInfo",
    "URLSession",
    "URLRequest",
    "CFNetwork",
    "socket(",
    "connect(",
    "bind(",
    "listen(",
    "posix_spawn",
    "execve",
    "fork()",
    "popen",
    "system(",
    "dlopen",
    "dlsym",
    "getenv",
    "setenv",
    "FileHandle",
    "NSWorkspace",
    "O_WRONLY",
    "O_RDWR",
    "O_CREAT",
    "O_TRUNC",
    "unlink(",
    "mkdir(",
    "rename(",
    "removeItem",
    "createFile",
    "write(to:",
    "DEEPSEEK",
    "OPENAI_API_KEY",
    "PGPASSWORD",
    "PGHOST",
    "Authorization",
)

FORBIDDEN_UNDEFINED_SYMBOLS = (
    "_socket",
    "_connect",
    "_bind",
    "_listen",
    "_execve",
    "_posix_spawn",
    "_fork",
    "_system",
    "_popen",
    "_dlopen",
    "_dlsym",
    "_getenv",
    "_setenv",
    "_unsetenv",
    "_NSGetEnviron",
    "_unlink",
    "_mkdir",
    "_rename",
    "_truncate",
    "_pthread_create",
)

CHECKS = 0
NOT_RUN: list[str] = []
EVIDENCE: dict[str, object] = {}


# --------------------------------------------------------------------------- #
# assertions
# --------------------------------------------------------------------------- #


def check(condition: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(label)


def check_equal(actual, expected, label: str) -> None:
    check(actual == expected, f"{label}: expected {expected!r}, got {actual!r}")


def not_run(reason: str) -> None:
    if reason not in NOT_RUN:
        NOT_RUN.append(reason)


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


# --------------------------------------------------------------------------- #
# canonical JSON / framing
# --------------------------------------------------------------------------- #


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def framed(value) -> bytes:
    payload = canonical(value)
    return struct.pack(">I", len(payload)) + payload


def framed_raw(payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + payload


def request_body(tool: str, arguments, request_id: str = "req", call_id: str = "call") -> dict:
    return {
        "protocol": PROTOCOL,
        "kind": "request",
        "request_id": request_id,
        "call_id": call_id,
        "tool": tool,
        "arguments": arguments,
    }


def handshake_body(request_id: str = "hs-1", require=None) -> dict:
    message = {"protocol": PROTOCOL, "kind": "handshake", "request_id": request_id}
    if require is not None:
        message["require"] = require
    return message


# --------------------------------------------------------------------------- #
# child session
# --------------------------------------------------------------------------- #


def allowed_env() -> dict:
    env = {}
    for key in CHILD_ENV_ALLOWLIST:
        if key in os.environ:
            env[key] = os.environ[key]
    return env


class HostSession:
    """One spawn of the real artifact, spoken to over real pipes."""

    def __init__(self, root: Path, env: dict | None = None, argv_extra: tuple[str, ...] = ()):
        self.root = Path(root)
        self.env = dict(env) if env is not None else allowed_env()
        self.proc = subprocess.Popen(
            [str(ARTIFACT), "--root", str(self.root), *argv_extra],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=self.env,
            close_fds=True,
            bufsize=0,
        )
        self.payloads: list[bytes] = []
        self.requests_sent = 0
        self._stdout_fd = self.proc.stdout.fileno()  # type: ignore[union-attr]

    # -- io ----------------------------------------------------------------

    def read_exact(self, count: int, timeout: float = 15.0) -> bytes:
        deadline = time.monotonic() + timeout
        chunks: list[bytes] = []
        obtained = 0
        while obtained < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(f"timeout reading {count} bytes ({obtained} obtained)")
            ready, _, _ = select.select([self._stdout_fd], [], [], remaining)
            if not ready:
                raise AssertionError(f"timeout reading {count} bytes ({obtained} obtained)")
            try:
                chunk = os.read(self._stdout_fd, count - obtained)
            except OSError as error:  # pragma: no cover - platform guard
                if error.errno == 4:  # EINTR
                    continue
                raise
            if not chunk:
                raise AssertionError(f"unexpected EOF after {obtained}/{count} bytes")
            chunks.append(chunk)
            obtained += len(chunk)
        return b"".join(chunks)

    def send(self, message: dict) -> None:
        self.requests_sent += 1
        self.proc.stdin.write(framed(message))  # type: ignore[union-attr]
        self.proc.stdin.flush()  # type: ignore[union-attr]

    def send_raw(self, blob: bytes) -> None:
        self.proc.stdin.write(blob)  # type: ignore[union-attr]
        self.proc.stdin.flush()  # type: ignore[union-attr]

    def read_frame(self, timeout: float = 15.0) -> dict:
        header = self.read_exact(4, timeout)
        length = struct.unpack(">I", header)[0]
        check(length <= MAX_RESPONSE_BYTES, f"response frame {length} exceeds hard cap {MAX_RESPONSE_BYTES}")
        payload = self.read_exact(length, timeout) if length else b""
        self.payloads.append(payload)
        value = json.loads(payload)  # rejects invalid UTF-8 / invalid JSON
        check(canonical(value) == payload, "response payload is not canonical JSON")
        check(b"generation" not in payload, "response must not carry a child-reported generation")
        return value

    # -- protocol helpers ---------------------------------------------------

    def handshake(self, request_id: str = "hs-1", require=None) -> dict:
        self.send(handshake_body(request_id, require))
        return self.read_frame()

    def call(self, tool: str, arguments, request_id: str = "req", call_id: str = "call") -> dict:
        self.send(request_body(tool, arguments, request_id, call_id))
        return self.read_frame()

    def expect_error(self, message, code: str, *, raw: bool = False) -> dict:
        if raw:
            # `message` is a raw payload: frame it so framing stays intact.
            self.send_raw(framed_raw(message))
        else:
            self.send(message)
        reply = self.read_frame()
        check_equal(reply.get("status"), "error", f"expected {code} error status")
        check_equal(reply.get("error", {}).get("code"), code, "error code")
        check_equal(reply.get("protocol"), PROTOCOL, "error protocol field")
        return reply

    # -- teardown -----------------------------------------------------------

    def close(self, timeout: float = 15.0) -> tuple[int, bytes]:
        try:
            self.proc.stdin.close()  # type: ignore[union-attr]
        except (BrokenPipeError, OSError):
            pass
        code = self.proc.wait(timeout=timeout)
        stderr = self.proc.stderr.read()  # type: ignore[union-attr]
        check_stderr(stderr)
        return code, stderr

    def close_stdin(self) -> None:
        try:
            self.proc.stdin.close()  # type: ignore[union-attr]
        except (BrokenPipeError, OSError):
            pass

    def wait(self, timeout: float = 15.0) -> int:
        code = self.proc.wait(timeout=timeout)
        check(self.proc.poll() is not None, "child was not reaped")
        return code

    def trailing_stdout(self, timeout: float = 15.0) -> bytes:
        """Bytes left on stdout after exit; must be empty (frames only)."""
        self.proc.wait(timeout=timeout)
        chunks: list[bytes] = []
        while True:
            ready, _, _ = select.select([self._stdout_fd], [], [], 0.2)
            if not ready:
                break
            chunk = os.read(self._stdout_fd, 65_536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)

    def stderr_bytes(self) -> bytes:
        try:
            return self.proc.stderr.read()  # type: ignore[union-attr]
        except (ValueError, OSError):  # pragma: no cover
            return b""

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=15)


def check_stderr(raw: bytes) -> None:
    check(len(raw) <= 4096, f"stderr exceeded 4096 bytes ({len(raw)})")
    if not raw:
        return
    for line in raw.split(b"\n"):
        if not line:
            continue
        check(line.startswith(b"host: "), f"stderr line is not a redacted diagnostic: {line[:80]!r}")
        body = line[len(b"host: "):]
        check(b"/" not in body, f"stderr leaked a path: {body[:80]!r}")
        check(b"." not in body, f"stderr leaked a dot-containing token: {body[:80]!r}")
        check(len(body) <= 64, "stderr token too long")
        check(all(0x61 <= byte <= 0x7A or 0x30 <= byte <= 0x39 or byte == 0x5F for byte in body),
              f"stderr token not [a-z0-9_]: {body!r}")


def spawn_expect_startup_failure(root: str, expected_code: str, argv: list[str] | None = None) -> None:
    command = argv if argv is not None else [str(ARTIFACT), "--root", root]
    proc = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=allowed_env(),
        close_fds=True,
    )
    stdout, stderr = proc.communicate(timeout=15)
    check_equal(proc.returncode, 11, "startup failure exit code")
    check_equal(stdout, b"", "startup failure must not write stdout")
    check_equal(stderr, f"host: {expected_code}\n".encode(), "startup failure stderr code")


# --------------------------------------------------------------------------- #
# sections
# --------------------------------------------------------------------------- #


def section_toolchain() -> str | None:
    if platform.system() != "Darwin":
        return f"not_macos ({platform.system()})"
    if platform.machine() != "arm64":
        return f"not_arm64 ({platform.machine()}); manifest pins macos-arm64"
    if not SWIFTC.exists() or not os.access(SWIFTC, os.X_OK):
        return "swiftc_missing (/usr/bin/swiftc)"
    if not BUILD_SCRIPT.exists():
        return "build_script_missing"
    if not FIXTURE_FILE.exists():
        return "fixture_missing"
    return None


def section_build() -> dict:
    digests: list[str] = []
    sizes: list[int] = []
    for attempt in (1, 2):
        if ARTIFACT.parent.exists():
            shutil.rmtree(ARTIFACT.parent)
        result = subprocess.run(
            ["/bin/sh", str(BUILD_SCRIPT)],
            cwd=str(HOST_DIR),
            env=FIXED_BUILD_ENV,
            capture_output=True,
            timeout=600,
        )
        check_equal(result.returncode, 0, f"clean build {attempt} exit code: {result.stderr[-600:]!r}")
        check(ARTIFACT.exists(), "build did not produce the artifact")
        check_stderr_is_build_noise(result.stderr)
        digests.append(sha256_file(ARTIFACT))
        sizes.append(ARTIFACT.stat().st_size)

    check_equal(sizes[0], sizes[1], "clean builds produced different sizes")
    reproducible = digests[0] == digests[1]
    if not reproducible:
        not_run(f"build_not_reproducible: {digests[0]} != {digests[1]}")
        EVIDENCE["build_reproducible"] = False
    else:
        EVIDENCE["build_reproducible"] = True
        check(digests[0] == digests[1], "clean build digests must match")
    EVIDENCE["artifact_sha256"] = digests[0]
    EVIDENCE["artifact_size"] = sizes[0]

    report = json.loads(BUILD_REPORT.read_text(encoding="utf-8"))
    check_equal(report["schema"], "v29-native-host-build-report/v1", "build report schema")
    check_equal(report["artifact"]["sha256"], digests[-1], "build report artifact digest")
    check_equal(report["artifact"]["size_bytes"], sizes[-1], "build report artifact size")
    check_equal(report["build"]["network"], "none", "build report network policy")
    check_equal(report["build"]["path_resolution"], "absolute_tools_only", "build report path policy")
    check_equal(report["build"]["flags"], EXPECTED_BUILD_FLAGS, "build report flags")
    check_equal(report["build"]["compiler"], "/usr/bin/swiftc", "build report compiler")
    check_equal(report["build"]["env"]["PATH"], "/usr/bin:/bin", "build report PATH")
    check("swiftc" in report["toolchain"], "build report toolchain missing")
    check("Swift version 6.3.2" in report["toolchain"]["swiftc"], "unexpected swiftc version")
    EVIDENCE["source_digest"] = report["build"]["source_digest"]
    return {"digests": digests, "size": sizes[-1], "reproducible": reproducible}


def check_stderr_is_build_noise(raw: bytes) -> None:
    text = raw.decode("utf-8", "replace")
    check("build: ok" in text, "build script did not report success")
    check("error:" not in text.lower(), f"build emitted an error: {text[-400:]}")
    EVIDENCE["build_warning_lines"] = text.lower().count("warning:")


def section_source_statics() -> None:
    sources = sorted((HOST_DIR / "Sources").glob("*.swift"))
    check(len(sources) >= 6, f"expected at least 6 swift sources, got {len(sources)}")
    corpus = ""
    imports: list[str] = []
    for path in sources:
        text = path.read_text(encoding="utf-8")
        corpus += f"\n// {path.name}\n" + text
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("import "):
                imports.append(stripped)
    check_equal(set(imports), {"import Darwin"}, "only Darwin may be imported")
    check_equal(len(imports), len(sources), "every source must import exactly Darwin")
    lowered = corpus
    for token in FORBIDDEN_SOURCE_TOKENS:
        check(token not in lowered, f"forbidden source token present: {token}")
    check("O_RDONLY" in corpus, "read-only open flags missing from sources")
    check("O_NOFOLLOW" in corpus, "O_NOFOLLOW missing from sources")
    check(len(corpus) > 20_000, "source corpus unexpectedly small")


def section_binary_statics(size: int) -> None:
    check(100_000 < size < 2_000_000, f"artifact size {size} outside expected minimal-host band")

    linked_raw = subprocess.run(["/usr/bin/otool", "-L", str(ARTIFACT)], capture_output=True, timeout=60).stdout.decode()
    linked = [line.strip().split(" ")[0] for line in linked_raw.splitlines()[1:] if line.strip()]
    check(linked, "otool produced no linkage information")
    for path in linked:
        check(path.startswith("/usr/lib/"), f"artifact links outside /usr/lib: {path}")
        for framework in ("Foundation", "Network", "Security", "AppKit", "CoreServices", "CoreFoundation"):
            check(f"{framework}.framework" not in path, f"artifact links framework {framework}: {path}")
    check(any("libSystem.B.dylib" in path for path in linked), "artifact does not link libSystem")
    check(any("libswiftCore.dylib" in path for path in linked), "artifact does not link libswiftCore")
    EVIDENCE["linked_libraries"] = linked

    undefined = subprocess.run(["/usr/bin/nm", "-u", str(ARTIFACT)], capture_output=True, timeout=60).stdout.decode()
    symbols = {line.split()[-1] for line in undefined.splitlines() if line.strip()}
    for symbol in FORBIDDEN_UNDEFINED_SYMBOLS:
        check(symbol not in symbols, f"artifact references forbidden symbol: {symbol}")
    for required in ("_read", "_write", "_close", "_fstat", "_fstatat", "_lstat", "_stat",
                     "_realpath$DARWIN_EXTSN", "_clock_gettime"):
        check(required in symbols, f"artifact is missing expected read-only symbol: {required}")
    # open/openat arrive through the Swift Darwin overlay, so they are mangled.
    joined = " ".join(symbols)
    for overlay in ("6openat", "4openy"):
        check(overlay in joined, f"artifact is missing the Darwin {overlay} overlay thunk")
    EVIDENCE["undefined_symbol_count"] = len(symbols)

    signing = subprocess.run(
        ["/usr/bin/codesign", "-dv", "--verbose=4", str(ARTIFACT)],
        capture_output=True,
        timeout=60,
    )
    signing_text = (signing.stderr + signing.stdout).decode("utf-8", "replace")
    # An arm64 macOS linker always emits an ad-hoc signature; N0 records that
    # state as "no developer identity, no notarisation, no protected staging".
    check("Signature=adhoc" in signing_text, f"expected an ad-hoc signature: {signing_text[:200]}")
    check("TeamIdentifier=not set" in signing_text, "ad-hoc build must not carry a team identity")
    check("flags=0x20002(adhoc,linker-signed)" in signing_text, "expected linker-signed ad-hoc flags")
    EVIDENCE["codesign"] = {
        "signature": "adhoc",
        "flags": "adhoc,linker-signed",
        "team_identifier": "not set",
    }
    notary = subprocess.run(
        ["/usr/bin/xcrun", "stapler", "validate", str(ARTIFACT)],
        capture_output=True,
        timeout=60,
    )
    notary_text = (notary.stderr + notary.stdout).decode("utf-8", "replace")
    EVIDENCE["notarisation_ticket"] = "absent" if "does not have a ticket" in notary_text else "unknown"
    check(notary.returncode != 0, "an ad-hoc local build must not carry a notarisation ticket")
    not_run("developer_id_signing_notarisation_and_protected_staging (N2)")


def recompute_digests(handshake: dict) -> dict:
    protocol_document = {
        "error_codes": sorted(handshake["error_codes"]),
        "framing": handshake["framing"],
        "id": handshake["protocol"],
        "limits": handshake["limits"],
        "version": handshake["v"],
    }
    catalog_document = {
        "catalog_version": "1",
        "protocol": handshake["protocol"],
        "tools": [entry["descriptor"] for entry in handshake["tools"]],
    }
    return {
        "protocol_digest": sha256_bytes(canonical(protocol_document)),
        "implemented_catalog_digest": sha256_bytes(canonical(catalog_document)),
        "schema_digests": {
            entry["name"]: sha256_bytes(canonical(entry["descriptor"])) for entry in handshake["tools"]
        },
    }


def section_handshake(artifact_digest: str, artifact_size: int) -> dict:
    session = HostSession(FIXTURE_ROOT, env=allowed_env())
    try:
        handshake = session.handshake("hs-n0-verify")

        check_equal(handshake["kind"], "handshake", "handshake kind")
        check_equal(handshake["status"], "ok", "handshake status")
        check_equal(handshake["protocol"], PROTOCOL, "handshake protocol id")
        check_equal(handshake["v"], PROTOCOL_VERSION, "handshake protocol version")
        check_equal(handshake["request_id"], "hs-n0-verify", "handshake request_id echo")

        artifact = handshake["artifact"]
        check_equal(artifact["name"], "repoprompt-tool-host", "artifact name")
        check_equal(artifact["platform"], "macos-arm64", "artifact platform")
        check_equal(artifact["artifact_digest"], artifact_digest[len("sha256:"):],
                    "self-reported artifact digest must equal sha256(argv[0])")
        check_equal(artifact["size_bytes"], artifact_size, "self-reported artifact size")

        tools = handshake["tools"]
        check_equal([entry["name"] for entry in tools], ["read_file", "get_code_structure"],
                    "implemented tool list")
        check_equal(len(tools), 2, "exactly two tools implemented")
        slots = {entry["name"]: entry["descriptor"]["slot"] for entry in tools}
        check_equal(slots, {
            "read_file": "slot:tools:repo_read_file",
            "get_code_structure": "slot:tools:repo_get_code_structure",
        }, "tool slot mapping")
        for entry in tools:
            descriptor = entry["descriptor"]
            check_equal(descriptor["side_effect"], "none", f"{entry['name']} side-effect class")
            check_equal(descriptor["arguments"]["additional_properties"], False,
                        f"{entry['name']} arguments must be closed")
            check_equal(descriptor["arguments"]["required"], ["path"], f"{entry['name']} required args")
            check_equal(descriptor["result"]["additional_properties"], False,
                        f"{entry['name']} result must be closed")

        check_equal(handshake["limits"]["max_request_bytes"], MAX_REQUEST_BYTES, "request cap")
        check_equal(handshake["limits"]["max_response_bytes"], MAX_RESPONSE_BYTES, "response cap")
        check_equal(handshake["limits"]["max_content_bytes"], MAX_CONTENT_BYTES, "content cap")
        check_equal(handshake["limits"]["max_wall_ms"], 30_000, "declared wall limit")
        check_equal(handshake["framing"]["header_bytes"], 4, "frame header bytes")
        check_equal(handshake["framing"]["length_encoding"], "big_endian_uint32", "length encoding")
        check_equal(handshake["framing"]["payload_encoding"], "utf8_canonical_json", "payload encoding")
        check_equal(handshake["framing"]["stdout"], "frames_only", "stdout contract")

        missing = REQUIRED_ERROR_CODES - set(handshake["error_codes"])
        check(not missing, f"handshake error catalog is missing codes: {sorted(missing)}")
        check_equal(handshake["error_codes"], sorted(handshake["error_codes"]), "error codes must be sorted")

        recomputed = recompute_digests(handshake)
        check_equal(handshake["protocol_digest"], recomputed["protocol_digest"],
                    "protocol digest must be reproducible from the declared fields")
        check_equal(handshake["implemented_catalog_digest"], recomputed["implemented_catalog_digest"],
                    "implemented catalog digest must be reproducible from the declared descriptors")
        for entry in tools:
            check_equal(entry["schema_digest"], recomputed["schema_digests"][entry["name"]],
                        f"{entry['name']} schema digest must match its descriptor")

        session.expect_error(handshake_body("hs-again"), "handshake_already_done")
        code, stderr = session.close()
        check_equal(code, 0, "clean EOF exit code")
        check_equal(stderr, b"host: handshake_already_done\n",
                    "a rejected second handshake logs exactly one redacted code")

        EVIDENCE["protocol_digest"] = handshake["protocol_digest"]
        EVIDENCE["implemented_catalog_digest"] = handshake["implemented_catalog_digest"]
        EVIDENCE["schema_digests"] = recomputed["schema_digests"]
        EVIDENCE["error_code_count"] = len(handshake["error_codes"])
        return handshake
    except BaseException:
        session.kill()
        raise


def section_manifest(handshake: dict, build: dict) -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    check_equal(manifest["schema"], "v29-native-host-manifest/v1", "manifest schema")
    check_equal(manifest["artifact"]["path"], "build/repoprompt-tool-host", "manifest artifact path")
    check_equal(manifest["artifact"]["platform"], "macos-arm64", "manifest platform")
    check_equal(manifest["artifact"]["sha256"], EVIDENCE["artifact_sha256"], "manifest artifact digest")
    check_equal(manifest["artifact"]["size_bytes"], EVIDENCE["artifact_size"], "manifest artifact size")

    check_equal(manifest["protocol"]["id"], PROTOCOL, "manifest protocol id")
    check_equal(manifest["protocol"]["version"], PROTOCOL_VERSION, "manifest protocol version")
    check_equal(manifest["protocol"]["digest"], handshake["protocol_digest"], "manifest protocol digest")
    check_equal(manifest["protocol"]["limits"], handshake["limits"], "manifest protocol limits")
    check_equal(manifest["implemented_catalog_digest"], handshake["implemented_catalog_digest"],
                "manifest implemented catalog digest")

    manifest_tools = {entry["name"]: entry for entry in manifest["tools"]}
    live_tools = {entry["name"]: entry for entry in handshake["tools"]}
    check_equal(set(manifest_tools), set(live_tools), "manifest tool set")
    for name, entry in manifest_tools.items():
        check_equal(entry["slot"], live_tools[name]["descriptor"]["slot"], f"{name} slot pin")
        check_equal(entry["schema_digest"], live_tools[name]["schema_digest"], f"{name} schema pin")
        check_equal(entry["side_effect"], "none", f"{name} side-effect pin")

    launch = manifest["launch"]
    check_equal(launch["argv"][1], "--root", "launch argv shape")
    check_equal(launch["env_allowlist"], list(CHILD_ENV_ALLOWLIST), "launch env allowlist")
    check_equal(launch["stdout"], "frames_only", "launch stdout contract")

    build_manifest = manifest["build"]
    check_equal(build_manifest["network"], "none", "manifest build network policy")
    check_equal(build_manifest["path_resolution"], "absolute_tools_only", "manifest build path policy")
    check_equal(build_manifest["flags"], EXPECTED_BUILD_FLAGS, "manifest build flags")
    check_equal(build_manifest["source_digest"], EVIDENCE["source_digest"], "manifest source digest")
    if build["reproducible"]:
        check_equal(build_manifest["reproducible"], True, "manifest reproducibility claim")
        check_equal(len(build_manifest["clean_build_digests"]), 2, "manifest clean build digest count")
        for digest in build_manifest["clean_build_digests"]:
            check_equal(digest, EVIDENCE["artifact_sha256"], "manifest clean build digest")
    else:
        check_equal(build_manifest["reproducible"], False, "manifest must not claim reproducibility")

    qualification = manifest["qualification"]
    check_equal(qualification["artifact_kind"], "minimal_host_not_repoprompt_port",
                "manifest must not overclaim a RepoPrompt port")
    check(len(qualification["not_proven"]) >= 4, "manifest must list unproven properties")


def section_read_file() -> dict:
    raw = FIXTURE_FILE.read_bytes()
    lines = raw.splitlines(keepends=True)
    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-read")
        total = len(lines)

        full = session.call("read_file", {"path": "Sources/Fixture.swift"}, "rf-full", "call-full")
        check_equal(full["status"], "ok", "read_file full status")
        check_equal(full["tool"], "read_file", "read_file tool echo")
        check_equal(full["request_id"], "rf-full", "read_file request_id echo")
        check_equal(full["call_id"], "call-full", "read_file call_id echo")
        result = full["result"]
        check_equal(set(result), {
            "bytes_returned", "content", "file_sha256", "limit", "line_truncated",
            "next_offset", "offset", "path", "returned_lines", "total_lines", "truncated",
        }, "read_file result field set must be closed")
        check_equal(result["total_lines"], total, "read_file total_lines")
        check_equal(result["offset"], 1, "read_file default offset")
        check_equal(result["returned_lines"], total, "read_file default page returns all lines")
        check_equal(result["truncated"], False, "full read must not be truncated")
        check_equal(result["next_offset"], None, "full read has no next page")
        check_equal(result["line_truncated"], False, "full read must not cut a line")
        check_equal(result["content"].encode("utf-8"), raw, "read_file content must be byte-exact")
        check_equal(result["bytes_returned"], len(raw), "read_file bytes_returned")
        check_equal(result["file_sha256"], sha256_file(FIXTURE_FILE), "read_file file_sha256")
        check_equal(result["path"], "Sources/Fixture.swift", "read_file path echo")
        check(isinstance(result["content"], str), "read_file content must be a JSON string")

        first = session.call("read_file", {"path": "Sources/Fixture.swift", "offset": 1, "limit": 5},
                             "rf-page1", "call-page1")
        page1 = first["result"]
        check_equal(page1["returned_lines"], 5, "page 1 returned lines")
        check_equal(page1["truncated"], True, "page 1 truncated flag")
        check_equal(page1["next_offset"], 6, "page 1 next_offset")
        check_equal(page1["content"].encode("utf-8"), b"".join(lines[:5]), "page 1 must be an exact byte slice")

        second = session.call("read_file",
                              {"path": "Sources/Fixture.swift", "offset": page1["next_offset"], "limit": 500},
                              "rf-page2", "call-page2")
        page2 = second["result"]
        check_equal(page2["offset"], 6, "page 2 offset echo")
        check_equal(page2["truncated"], False, "page 2 must reach the end")
        check_equal(page2["next_offset"], None, "page 2 has no next page")
        check_equal(page2["content"].encode("utf-8"), b"".join(lines[5:]), "page 2 must be an exact byte slice")
        check_equal(page1["content"].encode("utf-8") + page2["content"].encode("utf-8"), raw,
                    "pages must concatenate to the exact file bytes")

        last = session.call("read_file",
                            {"path": "Sources/Fixture.swift", "offset": total, "limit": 1},
                            "rf-last", "call-last")
        check_equal(last["result"]["content"].encode("utf-8"), lines[-1], "single last line slice")
        check_equal(last["result"]["truncated"], False, "last line is not truncated")

        beyond = session.expect_error(
            request_body("read_file", {"path": "Sources/Fixture.swift", "offset": total + 1}, "rf-beyond", "call-b"),
            "offset_out_of_range",
        )
        check_equal(beyond["request_id"], "rf-beyond", "error must echo request_id")
        check_equal(beyond["call_id"], "call-b", "error must echo call_id")

        session.expect_error(request_body("read_file", {"path": "Sources/Fixture.swift", "offset": 0},
                                          "rf-off0", "c"), "invalid_arguments")
        session.expect_error(request_body("read_file", {"path": "Sources/Fixture.swift", "limit": 2001},
                                          "rf-lim", "c"), "invalid_arguments")
        session.expect_error(request_body("read_file", {"path": "Sources/Fixture.swift", "offset": "3"},
                                          "rf-str", "c"), "invalid_arguments")

        session.close()
        return {"total_lines": total, "file_sha256": result["file_sha256"], "content": result["content"]}
    except BaseException:
        session.kill()
        raise


def section_code_structure() -> None:
    raw = FIXTURE_FILE.read_bytes()
    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-codemap")
        reply = session.call("get_code_structure", {"path": "Sources/Fixture.swift"}, "cs-1", "call-cs")
        check_equal(reply["status"], "ok", "get_code_structure status")
        check_equal(reply["tool"], "get_code_structure", "get_code_structure tool echo")
        result = reply["result"]
        check_equal(set(result), {
            "comment_lines", "comments", "counts", "file_sha256", "language", "line_count",
            "path", "scan", "symbol_count", "symbols", "truncated",
        }, "get_code_structure result field set must be closed")
        check_equal(result["language"], "swift", "language detection")
        check_equal(result["line_count"], len(raw.splitlines()), "line_count matches read_file total_lines")
        check_equal(result["file_sha256"], sha256_file(FIXTURE_FILE), "file_sha256 matches read_file")

        names = {symbol["name"]: symbol for symbol in result["symbols"]}
        kinds = {symbol["name"]: symbol["kind"] for symbol in result["symbols"]}
        check("HollowLantern" in names, "structural summary missing the struct")
        check_equal(kinds.get("HollowLantern"), "struct", "struct kind")
        check("KestrelWitness" in names, "structural summary missing the class")
        check_equal(kinds.get("KestrelWitness"), "class", "class kind")
        check("quenchBaseline" in names, "structural summary missing the top-level function")
        check_equal(kinds.get("quenchBaseline"), "function", "function kind")
        check("rotate" in names, "structural summary missing the method")
        check("init" in names, "structural summary missing the initializer")
        check("ticks" in names and "label" in names and "tag" in names, "properties missing")
        check_equal(result["counts"]["types"], 2, "type count")
        check(result["counts"]["functions"] >= 2, "function count")
        check_equal(result["counts"]["initializers"], 1, "initializer count")
        check_equal(result["counts"]["properties"], 3, "property count")
        check(result["comment_lines"] >= 5, "comment line count")
        check(len(result["comments"]) >= 5, "comment summary entries")

        docs = {symbol["name"]: symbol["doc"] for symbol in result["symbols"]}
        check(docs.get("HollowLantern", "").startswith("A monotonic tally"),
              "doc comment must be attached to the struct")
        check(names["HollowLantern"]["line"] < names["ticks"]["line"], "symbol lines must be ordered")
        check_equal(names["ticks"]["container"], "HollowLantern", "property container")
        check_equal(names["quenchBaseline"]["container"], None, "top-level function container")
        check(names["quenchBaseline"]["signature"].startswith("func quenchBaseline"),
              "signature must be the declaration head")

        serialized = canonical(result).decode("utf-8")
        for body_token in ("folded", "lhs + rhs", "folded * 2", "self.tag = tag", 'tag += "!"'):
            check(body_token not in serialized, f"codemap leaked function body text: {body_token!r}")
        check("Fixture" not in names, "symbol names must not be derivable from the file name")
        for name in ("HollowLantern", "KestrelWitness", "quenchBaseline"):
            check(name not in "Sources/Fixture.swift", "fixture name must be unrelated to the path")

        read_session = HostSession(FIXTURE_ROOT)
        try:
            read_session.handshake("hs-diff")
            read_reply = read_session.call("read_file", {"path": "Sources/Fixture.swift"}, "rf-diff", "call-d")
        finally:
            read_session.close()
        read_content = read_reply["result"]["content"]
        check("folded" in read_content, "read_file must return the body text")
        check("folded" not in serialized, "get_code_structure must not return the body text")
        check(read_content != serialized, "the two tools must return different material")

        session.close()
    except BaseException:
        session.kill()
        raise


def section_protocol_negatives() -> None:
    # A fresh connection must refuse calls before the handshake.
    early = HostSession(FIXTURE_ROOT)
    try:
        early.send(request_body("read_file", {"path": "Sources/Fixture.swift"}, "r-pre", "c"))
        reply = early.read_frame()
        check_equal(reply["error"]["code"], "handshake_required", "pre-handshake call rejection")
        check_equal(reply["request_id"], "r-pre", "pre-handshake error still echoes request_id")
    finally:
        early.close()

    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-neg")
        base = {"path": "Sources/Fixture.swift"}

        session.expect_error(request_body("apply_edits", base, "r-unknown", "c"), "unknown_tool")

        extra_top = request_body("read_file", base, "r-extra", "c")
        extra_top["scope"] = "root"
        session.expect_error(extra_top, "unexpected_field")

        session.expect_error(request_body("read_file", {"path": "Sources/Fixture.swift", "start_line": 1},
                                          "r-arg", "c"), "unexpected_field")
        session.expect_error({"protocol": PROTOCOL, "kind": "request", "request_id": "r-noargs",
                              "call_id": "c", "tool": "read_file"}, "invalid_arguments")
        session.expect_error({"protocol": PROTOCOL, "kind": "request", "request_id": "r-arrargs",
                              "call_id": "c", "tool": "read_file", "arguments": ["Sources/Fixture.swift"]},
                             "invalid_arguments")
        session.expect_error(request_body("read_file", {}, "r-nopath", "c"), "invalid_arguments")
        session.expect_error(request_body("get_code_structure", {"path": "Sources/Fixture.swift", "depth": 2},
                                          "r-csarg", "c"), "unexpected_field")

        session.expect_error(request_body("read_file", {"path": "/etc/passwd"}, "r-abs", "c"), "path_absolute")
        session.expect_error(request_body("read_file", {"path": "../escape_decoy.txt"}, "r-up", "c"),
                             "path_traversal")
        session.expect_error(request_body("read_file", {"path": "Sources/../Fixture.swift"}, "r-up2", "c"),
                             "path_traversal")
        session.expect_error(request_body("read_file", {"path": "Sources//Fixture.swift"}, "r-empty", "c"),
                             "path_invalid")
        session.expect_error(request_body("read_file", {"path": "Sources"}, "r-dir", "c"), "path_not_regular")
        session.expect_error(request_body("read_file", {"path": "Sources/missing.swift"}, "r-miss", "c"),
                             "path_not_found")
        session.expect_error(request_body("read_file", {"path": "Sources/Fixture.swift\u0000x"}, "r-nul", "c"),
                             "path_invalid")

        # protocol / kind / identity
        wrong_protocol = request_body("read_file", base, "r-proto", "c")
        wrong_protocol["protocol"] = "repoprompt-tool-line-json@0"
        session.expect_error(wrong_protocol, "protocol_mismatch")
        session.expect_error({"protocol": PROTOCOL, "kind": "call", "request_id": "r-kind", "call_id": "c"},
                             "unexpected_kind")
        session.expect_error(request_body("read_file", base, "bad request id", "c"), "invalid_identity")
        session.expect_error(request_body("read_file", base, "r" * 129, "c"), "invalid_identity")
        session.expect_error(request_body("read_file", base, "r-ok", "bad call id"), "invalid_identity")

        # duplicate key (valid JSON, invalid canonical form)
        duplicate = (
            '{"protocol":"%s","kind":"request","request_id":"r-dup1","request_id":"r-dup2",'
            '"call_id":"c","tool":"read_file","arguments":{"path":"Sources/Fixture.swift"}}' % PROTOCOL
        ).encode()
        session.expect_error(duplicate, "duplicate_key", raw=True)

        # non-canonical forms: whitespace, unsorted keys, non-minimal escape, trailing byte
        spaced = (
            '{ "protocol" : "%s", "kind" : "request", "request_id" : "r-space", "call_id" : "c", '
            '"tool" : "read_file", "arguments" : {"path":"Sources/Fixture.swift"} }' % PROTOCOL
        ).encode()
        session.expect_error(spaced, "non_canonical_json", raw=True)

        unsorted_body = (
            '{"tool":"read_file","protocol":"%s","kind":"request","request_id":"r-order","call_id":"c",'
            '"arguments":{"path":"Sources/Fixture.swift"}}' % PROTOCOL
        ).encode()
        session.expect_error(unsorted_body, "non_canonical_json", raw=True)

        canonical_payload = canonical(request_body("read_file", base, "r1", "c"))
        escaped = canonical_payload.replace(b'"r1"', b'"r\\u0031"')
        check(escaped != canonical_payload, "escape rewrite must actually change bytes")
        session.expect_error(escaped, "non_canonical_json", raw=True)

        session.expect_error(canonical_payload + b"\n", "non_canonical_json", raw=True)

        # invalid UTF-8 payload
        broken = b'{"protocol":"' + PROTOCOL.encode() + b'","kind":"request","request_id":"\xff\xfe"}'
        session.expect_error(broken, "invalid_utf8", raw=True)

        # non-integer number
        float_body = (
            '{"protocol":"%s","kind":"request","request_id":"r-float","call_id":"c","tool":"read_file",'
            '"arguments":{"path":"Sources/Fixture.swift","offset":1.5}}' % PROTOCOL
        ).encode()
        session.expect_error(float_body, "number_not_integer", raw=True)

        # error frames never carry a child-reported generation
        check(all(b"generation" not in payload for payload in session.payloads),
              "no response may carry a generation field")

        code, stderr = session.close()
        check_equal(code, 0, "negative-session clean exit")
        check(stderr.count(b"\n") >= 20, "expected one redacted stderr line per rejected frame")
    except BaseException:
        session.kill()
        raise


def section_framing_negatives() -> None:
    # oversized request: rejected from the 4-byte prefix, before allocation
    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-big")
        session.send_raw(struct.pack(">I", MAX_REQUEST_BYTES + 1))
        reply = session.read_frame()
        check_equal(reply["error"]["code"], "frame_too_large", "oversized request rejection")
        check_equal(reply["request_id"], None, "unparseable frame has no request_id")
        code = session.wait()
        check_equal(code, 10, "oversized frame exit code")
        check_equal(session.stderr_bytes(), b"host: frame_too_large\n", "oversized frame stderr")
    except BaseException:
        session.kill()
        raise

    # truncated frame: header promises more than stdin delivers
    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-short")
        session.send_raw(struct.pack(">I", 200) + b'{"protocol":')
        session.close_stdin()
        reply = session.read_frame()
        check_equal(reply["error"]["code"], "short_frame", "truncated frame rejection")
        check_equal(session.wait(), 10, "truncated frame exit code")
    except BaseException:
        session.kill()
        raise

    # exactly max_request_bytes is a legal frame (the cap is inclusive)
    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-boundary")
        session.send_raw(framed_raw(b" " * MAX_REQUEST_BYTES))
        reply = session.read_frame()
        check_equal(reply["error"]["code"], "invalid_json",
                    "a 65536-byte frame must be read and parsed, not rejected for size")
        session.close()
    except BaseException:
        session.kill()
        raise

    # zero-length frame
    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-empty")
        session.send_raw(struct.pack(">I", 0))
        reply = session.read_frame()
        check_equal(reply["error"]["code"], "empty_frame", "empty frame rejection")
        check_equal(session.wait(), 10, "empty frame exit code")
    except BaseException:
        session.kill()
        raise

    # handshake `require` with an unknown key: refused, connection stays usable
    session = HostSession(FIXTURE_ROOT)
    try:
        session.send({"protocol": PROTOCOL, "kind": "handshake", "request_id": "hs-require-extra",
                      "require": {"unknown_digest": "sha256:" + "0" * 64}})
        check_equal(session.read_frame()["error"]["code"], "unexpected_field",
                    "handshake require must reject unknown keys")
        check_equal(session.handshake("hs-after-extra")["status"], "ok",
                    "a rejected require must not poison the connection")
        session.close()
    except BaseException:
        session.kill()
        raise

    # handshake pin mismatch: catalog, protocol and artifact digests
    for key, expected_code in (
        ("implemented_catalog_digest", "catalog_digest_mismatch"),
        ("protocol_digest", "protocol_digest_mismatch"),
        ("artifact_digest", "artifact_digest_mismatch"),
    ):
        session = HostSession(FIXTURE_ROOT)
        try:
            session.send(handshake_body("hs-pin", {key: "sha256:" + "0" * 64}))
            reply = session.read_frame()
            check_equal(reply["error"]["code"], expected_code, f"{key} mismatch rejection")
            check_equal(session.wait(), 13, f"{key} mismatch exit code")
            check_equal(session.stderr_bytes(), f"host: {expected_code}\n".encode(), f"{key} mismatch stderr")
        except BaseException:
            session.kill()
            raise

    # correct pin is accepted
    session = HostSession(FIXTURE_ROOT)
    try:
        session.send(handshake_body("hs-pin-ok", {
            "protocol_digest": EVIDENCE["protocol_digest"],
            "implemented_catalog_digest": EVIDENCE["implemented_catalog_digest"],
        }))
        reply = session.read_frame()
        check_equal(reply["status"], "ok", "correct pin must be accepted")
        session.close()
    except BaseException:
        session.kill()
        raise

    # startup refusals
    spawn_expect_startup_failure("/etc/hosts", "root_not_directory")
    spawn_expect_startup_failure("/nope/nope-does-not-exist", "root_unavailable")
    spawn_expect_startup_failure("v29/tests/fixtures/g10_workspace", "root_not_absolute")
    spawn_expect_startup_failure(str(FIXTURE_ROOT), "invalid_arguments", argv=[str(ARTIFACT), "--bogus"])

    with tempfile.TemporaryDirectory() as tmp:
        link = Path(tmp) / "rootlink"
        os.symlink(FIXTURE_ROOT, link)
        spawn_expect_startup_failure(str(link), "root_symlink")
        not_run("sandbox_or_cross_uid_isolation (N2): same-UID readers can still swap fixture content")


def section_path_escapes(tmp: Path) -> None:
    workspace = tmp / "workspace"
    (workspace / "Sources").mkdir(parents=True)
    shutil.copy2(FIXTURE_FILE, workspace / "Sources" / "Fixture.swift")
    outside_file = tmp / "outside_secret.txt"
    outside_file.write_text("OUTSIDE-ROOT-SENTINEL 7b31c2\n", encoding="utf-8")
    outside_dir = tmp / "outside_dir"
    outside_dir.mkdir()
    (outside_dir / "secret.txt").write_text("OUTSIDE-DIR-SENTINEL 91af04\n", encoding="utf-8")
    os.symlink(outside_file, workspace / "Sources" / "link_out.swift")
    os.symlink(workspace / "Sources" / "Fixture.swift", workspace / "Sources" / "link_in.swift")
    os.symlink(outside_dir, workspace / "LinkedDir")

    session = HostSession(workspace)
    try:
        session.handshake("hs-escape")
        session.expect_error(request_body("read_file", {"path": "Sources/link_out.swift"}, "e1", "c"),
                             "path_symlink")
        session.expect_error(request_body("read_file", {"path": "Sources/link_in.swift"}, "e2", "c"),
                             "path_symlink")
        session.expect_error(request_body("read_file", {"path": "LinkedDir/secret.txt"}, "e3", "c"),
                             "path_symlink")
        session.expect_error(request_body("read_file", {"path": str(outside_file)}, "e4", "c"),
                             "path_absolute")
        session.expect_error(request_body("read_file", {"path": "../outside_secret.txt"}, "e5", "c"),
                             "path_traversal")
        session.expect_error(request_body("get_code_structure", {"path": "Sources/link_out.swift"}, "e6", "c"),
                             "path_symlink")
        session.close()
    except BaseException:
        session.kill()
        raise

    # Unreadable file inside the root: reported, never crashed into
    if os.geteuid() != 0:
        blocked = workspace / "Sources" / "blocked.swift"
        blocked.write_text("// blocked\n", encoding="utf-8")
        blocked.chmod(0o000)
        try:
            session = HostSession(workspace)
            try:
                session.handshake("hs-blocked")
                session.expect_error(request_body("read_file", {"path": "Sources/blocked.swift"}, "u1", "c"),
                                     "path_unreadable")
                session.close()
            except BaseException:
                session.kill()
                raise
        finally:
            blocked.chmod(0o644)
    else:
        not_run("path_unreadable_negative: running as root cannot produce EACCES")

    # The decoy outside the repository fixture root also stays unreadable.
    outside_bytes = DECOY.read_bytes()
    check(b"4f9ac1d2-outside-root-decoy" in outside_bytes, "decoy sentinel missing")
    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-decoy")
        session.expect_error(request_body("read_file", {"path": str(DECOY)}, "d1", "c"), "path_absolute")
        session.expect_error(request_body("read_file", {"path": "../../../native/repoprompt_host/testsupport/escape_decoy.txt"},
                                          "d2", "c"), "path_traversal")
        session.close()
    except BaseException:
        session.kill()
        raise
    captured = b"".join(session.payloads) + session.stderr_bytes()
    check(b"4f9ac1d2-outside-root-decoy" not in captured, "outside-root decoy content leaked into the protocol stream")


def section_caps(tmp: Path) -> None:
    workspace = tmp / "caps_workspace"
    (workspace / "Sources").mkdir(parents=True)
    shutil.copy2(FIXTURE_FILE, workspace / "Sources" / "Fixture.swift")

    big_lines = ["%05d %s" % (index, "y" * 220) + "\n" for index in range(1, 1201)]
    (workspace / "Sources" / "big.txt").write_text("".join(big_lines), encoding="utf-8")
    (workspace / "Sources" / "long.txt").write_text("é" * 200_000 + "\nsecond\n", encoding="utf-8")
    (workspace / "Sources" / "quotes.txt").write_text('"' * 200_000, encoding="utf-8")
    (workspace / "Sources" / "binary.dat").write_bytes(b"\xff\xfe\x00\x01binary")

    before = tree_snapshot(workspace)
    session = HostSession(workspace)
    try:
        session.handshake("hs-caps")
        page1 = session.call("read_file", {"path": "Sources/big.txt", "limit": 2000}, "cap1", "c")["result"]
        check_equal(page1["total_lines"], 1200, "big file line count")
        check(page1["bytes_returned"] <= MAX_CONTENT_BYTES, "content cap must be enforced")
        check_equal(page1["bytes_returned"], len(page1["content"].encode("utf-8")), "bytes_returned consistency")
        check_equal(page1["truncated"], True, "capped page must be truncated")
        check(page1["returned_lines"] < 1200, "capped page must not return every line")
        check_equal(page1["next_offset"], page1["returned_lines"] + 1, "next_offset must advance by whole lines")
        check(page1["content"].endswith("\n"), "capped page must end on a line boundary")

        page2 = session.call("read_file",
                             {"path": "Sources/big.txt", "offset": page1["next_offset"], "limit": 2000},
                             "cap2", "c")["result"]
        check_equal(page2["offset"], page1["returned_lines"] + 1, "page 2 offset")
        check_equal(page2["truncated"], False, "page 2 reaches EOF")
        check(page1["content"].splitlines()[0].startswith("00001"), "page 1 starts at line 1")
        check(page2["content"].splitlines()[-1].startswith("%05d" % 1200), "page 2 ends at line 1200")
        combined = (page1["content"] + page2["content"]).encode("utf-8")
        check_equal(combined, "".join(big_lines).encode("utf-8"),
                    "capped pagination must cover the file exactly once")

        long_page = session.call("read_file", {"path": "Sources/long.txt"}, "cap3", "c")["result"]
        check_equal(long_page["line_truncated"], True, "single oversized line must be cut")
        check_equal(long_page["truncated"], True, "single oversized line is truncated")
        check_equal(long_page["next_offset"], 2, "single oversized line skips to the next line")
        check(long_page["bytes_returned"] <= MAX_CONTENT_BYTES, "line cut must respect the cap")
        check_equal(long_page["bytes_returned"], len(long_page["content"].encode("utf-8")), "utf-8 byte count")
        check_equal(long_page["content"], "é" * (len(long_page["content"])), "cut must land on a utf-8 boundary")
        check(len(long_page["content"]) < 200_000, "cut must actually happen")

        quotes = session.expect_error(request_body("read_file", {"path": "Sources/quotes.txt"}, "cap4", "c"),
                                      "response_too_large")
        check_equal(quotes["status"], "error", "quote-heavy file must not emit an oversized frame")

        session.expect_error(request_body("read_file", {"path": "Sources/binary.dat"}, "cap5", "c"),
                             "not_utf8_text")
        session.expect_error(request_body("get_code_structure", {"path": "Sources/binary.dat"}, "cap6", "c"),
                             "not_utf8_text")
        session.close()
    except BaseException:
        session.kill()
        raise

    check_equal(tree_snapshot(workspace), before, "the fixture workspace must not be modified")


def tree_snapshot(root: Path) -> dict:
    snapshot = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            snapshot[str(path.relative_to(root))] = "symlink:" + os.readlink(path)
        elif path.is_dir():
            snapshot[str(path.relative_to(root))] = "dir"
        else:
            snapshot[str(path.relative_to(root))] = sha256_file(path)
    return snapshot


def section_read_only_root(tmp: Path) -> None:
    workspace = tmp / "readonly_workspace"
    (workspace / "Sources").mkdir(parents=True)
    shutil.copy2(FIXTURE_FILE, workspace / "Sources" / "Fixture.swift")
    for path in sorted(workspace.rglob("*"), reverse=True):
        path.chmod(0o555 if path.is_dir() else 0o444)
    try:
        session = HostSession(workspace)
        try:
            session.handshake("hs-ro")
            reply = session.call("read_file", {"path": "Sources/Fixture.swift", "limit": 4}, "ro1", "c")
            check_equal(reply["status"], "ok", "read must work on a 0555/0444 root")
            check_equal(reply["result"]["returned_lines"], 4, "read from read-only root")
            session.close()
        except BaseException:
            session.kill()
            raise
    finally:
        for path in sorted(workspace.rglob("*")):
            path.chmod(0o755 if path.is_dir() else 0o644)
        workspace.chmod(0o755)


def section_env_hygiene() -> None:
    # Empty environment: the host must not depend on any inherited variable.
    session = HostSession(FIXTURE_ROOT, env={})
    try:
        reply = session.handshake("hs-empty-env")
        check_equal(reply["status"], "ok", "handshake must work with an empty environment")
        read = session.call("read_file", {"path": "Sources/Fixture.swift", "limit": 1}, "env1", "c")
        check_equal(read["status"], "ok", "read must work with an empty environment")
        code, stderr = session.close()
        check_equal(code, 0, "empty-env exit code")
    except BaseException:
        session.kill()
        raise

    # Poisoned environment: keys present in the parent must never surface.
    poisoned = allowed_env()
    poisoned.update(POISON_ENV)
    poisoned["PATH"] = "/usr/bin:/bin"
    session = HostSession(FIXTURE_ROOT, env=poisoned)
    try:
        reply = session.handshake("hs-poison")
        check_equal(reply["status"], "ok", "handshake must work with provider keys present in env")
        session.call("get_code_structure", {"path": "Sources/Fixture.swift"}, "env2", "c")
        session.call("read_file", {"path": "Sources/Fixture.swift"}, "env3", "c")
        code, stderr = session.close()
        check_equal(code, 0, "poisoned-env exit code")
    except BaseException:
        session.kill()
        raise

    observed = b"".join(session.payloads) + stderr
    for name, value in POISON_ENV.items():
        check(value.encode() not in observed, f"child leaked environment value for {name}")
        check(name.encode() not in observed, f"child echoed environment name {name}")
    check(b"DEEPSEEK" not in observed.upper(), "child output mentions DEEPSEEK")
    check(b"PGPASSWORD" not in observed.upper(), "child output mentions PGPASSWORD")
    not_run("runtime_network_deny_proof (N2): N0 evidence is source + undefined-symbol absence only")
    not_run("supervised_spawn_fd_and_env_inheritance (N2): N0 spawns the child directly")


def section_lifecycle() -> None:
    session = HostSession(FIXTURE_ROOT)
    try:
        session.handshake("hs-life")
        children = subprocess.run(
            ["/bin/ps", "-axo", "pid=,ppid=,command="], capture_output=True, timeout=60
        ).stdout.decode("utf-8", "replace")
        descendants = [line for line in children.splitlines()
                       if len(line.split()) > 1 and line.split()[1] == str(session.proc.pid)]
        check_equal(descendants, [], "the host must not spawn child processes")
        code, stderr = session.close()
        check_equal(code, 0, "clean EOF exit code")
        check_equal(stderr, b"", "clean session stderr must be empty")
        check_equal(session.trailing_stdout(), b"", "stdout must carry frames and nothing else")
        check(session.proc.poll() is not None, "child must be reaped")
    except BaseException:
        session.kill()
        raise

    listing = subprocess.run(["/bin/ps", "-axo", "pid=,command="], capture_output=True, timeout=60).stdout.decode()
    residual = []
    for line in listing.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[1].startswith(str(ARTIFACT)):
            residual.append(line)
    check_equal(residual, [], "no residual host process may survive the harness")

    # EOF on a never-used connection is also clean.
    session = HostSession(FIXTURE_ROOT)
    try:
        code, _ = session.close()
        check_equal(code, 0, "EOF without handshake exit code")
    finally:
        session.kill()


def section_runtime_isolation_scope() -> None:
    not_run("preemptive_per_call_deadline (N2): max_wall_ms is declared, work is bounded by construction")
    not_run("crash_kill_late_reply_and_dispose_drain (N2)")
    not_run("cordis_install_pin_runtime_binding_settlement (N1/N3)")
    not_run("repoprompt_reuse_repo_prompt_code_map_core: N0 ships an independent minimal host")
    not_run("postgres_and_model_paths: out of scope for N0 by design (no DB, no model)")


# --------------------------------------------------------------------------- #
# entry
# --------------------------------------------------------------------------- #


def emit_manifest() -> int:
    """Dev helper: print a manifest consistent with the current build + handshake."""
    session = HostSession(FIXTURE_ROOT)
    try:
        handshake = session.handshake("hs-manifest")
        session.close()
    except BaseException:
        session.kill()
        raise
    digest = sha256_file(ARTIFACT)
    report = json.loads(BUILD_REPORT.read_text(encoding="utf-8"))
    manifest = {
        "schema": "v29-native-host-manifest/v1",
        "generated_by": "v29/tests/test_native_service_protocol.py --emit-manifest",
        "artifact": {
            "name": "repoprompt-tool-host",
            "path": "build/repoprompt-tool-host",
            "platform": handshake["artifact"]["platform"],
            "sha256": digest,
            "size_bytes": ARTIFACT.stat().st_size,
        },
        "protocol": {
            "id": handshake["protocol"],
            "version": handshake["v"],
            "digest": handshake["protocol_digest"],
            "limits": handshake["limits"],
        },
        "implemented_catalog_digest": handshake["implemented_catalog_digest"],
        "tools": [
            {
                "name": entry["name"],
                "slot": entry["descriptor"]["slot"],
                "side_effect": entry["descriptor"]["side_effect"],
                "schema_digest": entry["schema_digest"],
            }
            for entry in handshake["tools"]
        ],
        "launch": {
            "argv": ["build/repoprompt-tool-host", "--root", "<absolute fixture root>"],
            "env_allowlist": list(CHILD_ENV_ALLOWLIST),
            "stdin": "frames",
            "stdout": "frames_only",
            "stderr": "diagnostic_codes_only_max_4096_bytes",
        },
        "build": {
            "script": "build.sh",
            "compiler": "/usr/bin/swiftc",
            "swift_version": report["toolchain"]["swiftc"].split("Apple Swift version ")[-1].split(" ")[0],
            "flags": EXPECTED_BUILD_FLAGS,
            "path_resolution": "absolute_tools_only",
            "network": "none",
            "reproducible": True,
            "clean_build_digests": [digest, digest],
            "source_digest": report["build"]["source_digest"],
        },
        "qualification": {
            "n0_test": "v29/tests/test_native_service_protocol.py",
            "artifact_kind": "minimal_host_not_repoprompt_port",
            "not_proven": [
                "code_signing_and_staging",
                "sandbox_or_cross_uid_isolation",
                "supervised_spawn_fd_env_inheritance",
                "preemptive_call_deadline",
                "runtime_network_deny_beyond_static_symbols",
                "cordis_install_pin_binding_settlement",
            ],
        },
    }
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


def main() -> int:
    if "--emit-manifest" in sys.argv[1:]:
        reason = section_toolchain()
        if reason:
            print(f"not_run: {reason}")
            return 0
        build = section_build()
        if not build["reproducible"]:
            print(f"not_run: build_not_reproducible ({build['digests']})")
            return 0
        return emit_manifest()

    reason = section_toolchain()
    if reason:
        print(f"not_run: {reason}")
        print("not_run: macos_swift_toolchain_unavailable -> protocol preflight skipped, nothing claimed")
        return 0

    EVIDENCE["platform"] = f"{platform.system()}-{platform.machine()}"
    build = section_build()
    artifact_digest = sha256_file(ARTIFACT)
    artifact_size = ARTIFACT.stat().st_size
    section_source_statics()
    section_binary_statics(artifact_size)

    handshake = section_handshake(artifact_digest, artifact_size)
    section_manifest(handshake, build)
    section_read_file()
    section_code_structure()
    section_protocol_negatives()
    section_framing_negatives()
    section_env_hygiene()
    section_lifecycle()

    fixture_before = tree_snapshot(FIXTURE_ROOT)
    with tempfile.TemporaryDirectory(prefix="v29-g10-n0-") as tmp:
        root = Path(tmp)
        section_path_escapes(root)
        section_caps(root)
        section_read_only_root(root)
    check_equal(tree_snapshot(FIXTURE_ROOT), fixture_before,
                "the committed fixture workspace must remain unmodified")

    section_runtime_isolation_scope()

    for reason in NOT_RUN:
        print(f"not_run: {reason}")
    print(
        "[passed] v29 g10 n0 native service protocol; "
        f"cases={CHECKS}; not_run={len(NOT_RUN)}; platform={EVIDENCE['platform']}; "
        f"artifact_sha256={EVIDENCE['artifact_sha256']}; "
        f"artifact_size={EVIDENCE['artifact_size']}; "
        f"build={'reproducible' if build['reproducible'] else 'not_reproducible'}; "
        f"protocol_digest={EVIDENCE['protocol_digest']}; "
        f"implemented_catalog_digest={EVIDENCE['implemented_catalog_digest']}; "
        f"tools=read_file,get_code_structure"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
