"""V29 G10 N1: closed native-service descriptor contract (`NativeServiceDescriptorV1`).

This module is the Python half of the G10 install contract. It owns the closed
vocabulary, the canonical digest arithmetic and the three catalogue identities
described by `docs/plans/v29-native-tool-plane-2026-12-29.md` section 9.1:

``source_catalog_digest``
    what the generating source produced (admission is not implied);
``implemented_catalog_digest``
    what this artifact actually implements (pinned by N0's manifest);
``effective_catalog_digest``
    the two read-only schemas plus the model-tool-name -> slot mapping that a
    run is allowed to see. V29 recomputes it independently; the pin never
    changes because a generation succeeded or failed.

Nothing here talks to PostgreSQL, spawns a process or imports the N0 harness.
The SQL side (`v29/cordis/schema_native_service_v1.sql`) re-derives the same
digests; `v29/tests/test_native_service_registry.py` asserts both agree.
"""
from __future__ import annotations

import hmac
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from v29.contracts.envelope import canonical_digest, canonical_json_bytes

# --- closed vocabulary -----------------------------------------------------

PAYLOAD_VERSION = 1
DESCRIPTOR_VERSION = 1

ARTIFACT_KIND = "native_service"
ARTIFACT_KINDS = (ARTIFACT_KIND,)

# Only the reference macOS Swift toolchain is qualified. A different platform is
# refused rather than substituted: the protocol is transport-neutral, the
# artifact is not.
PLATFORMS = ("macos-arm64",)
TARGET_PLATFORM = "macos-arm64"

# The only trust class N1 admits. `third_party`, `unsigned` and anything else is
# outside this slice and must be refused by the narrow install entry.
TRUST_CLASSES = ("host_owned",)
TARGET_TRUST_CLASS = "host_owned"

PROTOCOL_ID = "repoprompt-tool-framed-json@1"
PROTOCOL_VERSION = 1

# The two tool contributions are fixed by N0. Order in the wire form is by name.
TOOL_NAME_TO_SLOT = {
    "get_code_structure": "slot:tools:repo_get_code_structure",
    "read_file": "slot:tools:repo_read_file",
}
TOOL_SLOTS = tuple(TOOL_NAME_TO_SLOT[name] for name in sorted(TOOL_NAME_TO_SLOT))
TOOL_NAMES = tuple(sorted(TOOL_NAME_TO_SLOT))
TOOL_CAPABILITY = "tool_call"
TOOL_SIDE_EFFECT = "none"
SIDE_EFFECTS = (TOOL_SIDE_EFFECT,)

EFFECTIVE_CATALOG_VERSION = "1"

# Contract tuple derived into the Cordis install `contracts` object. The handler
# digest is the pinned descriptor digest, so a contribution cannot outlive or
# out-drift the descriptor it was installed from.
NATIVE_CONTRACT_VERSION = "native-service-v1"

# Resource policy: hard bounds and the default a descriptor must fall inside.
RESOURCE_POLICY_KEYS = (
    "deadline_ms",
    "max_in_flight",
    "max_output_bytes",
    "max_request_bytes",
)
RESOURCE_POLICY_HARD_BOUNDS: Mapping[str, tuple[int, int]] = {
    "deadline_ms": (1, 30_000),
    "max_in_flight": (1, 1),
    "max_output_bytes": (1, 262_144),
    "max_request_bytes": (1, 65_536),
}
RESOURCE_POLICY_DEFAULTS: Mapping[str, int] = {
    "deadline_ms": 30_000,
    "max_in_flight": 1,
    "max_output_bytes": 262_144,
    "max_request_bytes": 65_536,
}

DESCRIPTOR_KEYS = frozenset(
    {"artifact", "catalogs", "identity", "protocol", "resource_policy", "root_binding", "tools"}
)
ARTIFACT_KEYS = frozenset({"digest", "kind", "platform", "signer", "size_bytes", "trust_class"})
PROTOCOL_KEYS = frozenset({"digest", "id", "version"})
CATALOG_KEYS = frozenset({"effective", "implemented", "source"})
IDENTITY_KEYS = frozenset({"name", "version"})
TOOL_KEYS = frozenset({"capability", "name", "schema_digest", "side_effect", "slot"})

PAYLOAD_KEYS = frozenset(
    {"approval_id", "descriptor", "fiber_id", "identity", "install_id", "owner", "scope", "v", "version"}
)

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_TEXT128 = re.compile(r"^[^\s](?:.{0,126}[^\s])?$", re.DOTALL)


class NativeContractError(ValueError):
    """A closed-set or digest violation; ``reason`` is a stable lowercase token."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(reason if not detail else f"{reason}: {detail}")

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.args[0] if self.args else self.reason


def _require(condition: bool, reason: str, detail: str = "") -> None:
    if not condition:
        raise NativeContractError(reason, detail)


def is_hex64(value: Any) -> bool:
    return isinstance(value, str) and bool(_HEX64.match(value))


def has_control_character(value: str) -> bool:
    """True when a string contains a C0 control character.

    Descriptor strings must not: the descriptor digest is computed with
    `v29.contracts.envelope` (which escapes C0 as `\\u00xx`) while the Cordis
    SQL and the native host both use the short `\\n`/`\\t` escapes. Refusing
    control characters here keeps the descriptor digest dialect-independent by
    construction.
    """
    return any(ord(character) <= 0x1F for character in value)


def is_uuid_text(value: Any) -> bool:
    return isinstance(value, str) and bool(_UUID.match(value))


def sha256_digest(value: Any) -> str:
    """``sha256:<hex>`` form used by the N0 manifest and the handshake."""
    return "sha256:" + canonical_digest(value)


def bare_digest(value: Any) -> str:
    """Lowercase hex form used by the Cordis columns (`*_digest` are 64 hex)."""
    return canonical_digest(value)


@dataclass(frozen=True)
class NativeToolContributionV1:
    """One read-only tool contribution: `name -> slot` plus its schema digest."""

    name: str
    slot: str
    schema_digest: str
    capability: str = TOOL_CAPABILITY
    side_effect: str = TOOL_SIDE_EFFECT

    def validate(self) -> None:
        _require(self.name in TOOL_NAME_TO_SLOT, "tool_name", repr(self.name))
        _require(
            self.slot == TOOL_NAME_TO_SLOT[self.name],
            "tool_slot",
            f"{self.name}={self.slot}",
        )
        _require(is_hex64(self.schema_digest), "tool_schema_digest", repr(self.schema_digest))
        _require(self.capability == TOOL_CAPABILITY, "tool_capability", repr(self.capability))
        _require(self.side_effect in SIDE_EFFECTS, "tool_side_effect", repr(self.side_effect))

    def payload(self) -> dict[str, Any]:
        return {
            "capability": self.capability,
            "name": self.name,
            "schema_digest": self.schema_digest,
            "side_effect": self.side_effect,
            "slot": self.slot,
        }

    @classmethod
    def from_payload(cls, value: Mapping[str, Any]) -> "NativeToolContributionV1":
        _require(isinstance(value, Mapping), "tool_shape", type(value).__name__)
        _require(set(value) == TOOL_KEYS, "tool_keys", ",".join(sorted(value)))
        contribution = cls(
            name=str(value["name"]),
            slot=str(value["slot"]),
            schema_digest=str(value["schema_digest"]),
            capability=str(value["capability"]),
            side_effect=str(value["side_effect"]),
        )
        contribution.validate()
        return contribution


def _resource_policy(value: Mapping[str, Any]) -> dict[str, int]:
    _require(isinstance(value, Mapping), "resource_policy_shape", type(value).__name__)
    _require(set(value) == set(RESOURCE_POLICY_KEYS), "resource_policy_keys", ",".join(sorted(value)))
    for key in RESOURCE_POLICY_KEYS:
        item = value[key]
        _require(type(item) is int, "resource_policy_int", key)
        low, high = RESOURCE_POLICY_HARD_BOUNDS[key]
        _require(low <= item <= high, "resource_policy_bound", f"{key}={item}")
    return {key: int(value[key]) for key in RESOURCE_POLICY_KEYS}


@dataclass(frozen=True)
class NativeArtifactIdentityV1:
    digest: str
    size_bytes: int
    platform: str = TARGET_PLATFORM
    signer: str = "adhoc:none"
    trust_class: str = TARGET_TRUST_CLASS
    kind: str = ARTIFACT_KIND

    def validate(self) -> None:
        _require(is_hex64(self.digest), "artifact_digest", repr(self.digest))
        _require(type(self.size_bytes) is int and self.size_bytes > 0, "artifact_size", repr(self.size_bytes))
        _require(self.platform in PLATFORMS, "artifact_platform", repr(self.platform))
        _require(isinstance(self.signer, str) and 1 <= len(self.signer) <= 128, "artifact_signer", repr(self.signer))
        _require(self.trust_class in TRUST_CLASSES, "artifact_trust_class", repr(self.trust_class))
        _require(self.kind in ARTIFACT_KINDS, "artifact_kind", repr(self.kind))

    def payload(self) -> dict[str, Any]:
        return {
            "digest": self.digest,
            "kind": self.kind,
            "platform": self.platform,
            "signer": self.signer,
            "size_bytes": self.size_bytes,
            "trust_class": self.trust_class,
        }

    @classmethod
    def from_payload(cls, value: Mapping[str, Any]) -> "NativeArtifactIdentityV1":
        _require(isinstance(value, Mapping), "artifact_shape", type(value).__name__)
        _require(set(value) == ARTIFACT_KEYS, "artifact_keys", ",".join(sorted(value)))
        artifact = cls(
            digest=str(value["digest"]),
            size_bytes=value["size_bytes"],
            platform=str(value["platform"]),
            signer=str(value["signer"]),
            trust_class=str(value["trust_class"]),
            kind=str(value["kind"]),
        )
        artifact.validate()
        return artifact


@dataclass(frozen=True)
class NativeProtocolIdentityV1:
    id: str = PROTOCOL_ID
    version: int = PROTOCOL_VERSION
    digest: str = ""

    def validate(self) -> None:
        _require(self.id == PROTOCOL_ID, "protocol_id", repr(self.id))
        _require(self.version == PROTOCOL_VERSION, "protocol_version", repr(self.version))
        _require(is_hex64(self.digest), "protocol_digest", repr(self.digest))

    def payload(self) -> dict[str, Any]:
        return {"digest": self.digest, "id": self.id, "version": self.version}

    @classmethod
    def from_payload(cls, value: Mapping[str, Any]) -> "NativeProtocolIdentityV1":
        _require(isinstance(value, Mapping), "protocol_shape", type(value).__name__)
        _require(set(value) == PROTOCOL_KEYS, "protocol_keys", ",".join(sorted(value)))
        protocol = cls(id=str(value["id"]), version=value["version"], digest=str(value["digest"]))
        protocol.validate()
        return protocol


@dataclass(frozen=True)
class NativeServiceDescriptorV1:
    """The typed `native_service` body of one Cordis install.

    ``tools`` is stored in wire (name-sorted) order and carries exactly the two
    frozen N0 tools. ``effective_catalog_digest`` must equal
    :meth:`computed_effective_catalog_digest`; the value is stored rather than
    derived so a pin can be compared byte-for-byte without re-deriving the
    policy that produced it.
    """

    identity_name: str
    identity_version: str
    artifact: NativeArtifactIdentityV1
    protocol: NativeProtocolIdentityV1
    source_catalog_digest: str
    implemented_catalog_digest: str
    effective_catalog_digest: str
    root_binding: str
    tools: tuple[NativeToolContributionV1, ...] = ()
    resource_policy: Mapping[str, int] = field(default_factory=lambda: dict(RESOURCE_POLICY_DEFAULTS))

    # -- constructors ------------------------------------------------------

    @classmethod
    def from_manifest(
        cls,
        manifest: Mapping[str, Any],
        *,
        identity_name: str = "repoprompt-tool-host",
        identity_version: str = "1",
        root_binding: str,
        resource_policy: Mapping[str, Any] | None = None,
        source_catalog_digest: str | None = None,
    ) -> "NativeServiceDescriptorV1":
        """Build from the N0 `manifest.json` without trusting it blindly."""
        artifact_node = manifest.get("artifact") or {}
        protocol_node = manifest.get("protocol") or {}
        tools_node = manifest.get("tools") or ()
        artifact_digest = str(artifact_node.get("sha256", ""))
        _require(artifact_digest.startswith("sha256:"), "artifact_digest_form", artifact_digest)
        tools = tuple(
            sorted(
                (
                    NativeToolContributionV1(
                        name=str(item["name"]),
                        slot=str(item["slot"]),
                        schema_digest=str(item["schema_digest"]).replace("sha256:", "", 1),
                    )
                    for item in tools_node
                ),
                key=lambda contribution: contribution.name.encode("utf-8"),
            )
        )
        descriptor = cls(
            identity_name=identity_name,
            identity_version=identity_version,
            artifact=NativeArtifactIdentityV1(
                digest=artifact_digest.replace("sha256:", "", 1),
                size_bytes=int(artifact_node.get("size_bytes", 0)),
                platform=str(artifact_node.get("platform", TARGET_PLATFORM)),
            ),
            protocol=NativeProtocolIdentityV1(
                id=str(protocol_node.get("id", PROTOCOL_ID)),
                version=int(protocol_node.get("version", PROTOCOL_VERSION)),
                digest=str(protocol_node.get("digest", "")).replace("sha256:", "", 1),
            ),
            source_catalog_digest=source_catalog_digest or ("0" * 64),
            implemented_catalog_digest=str(manifest.get("implemented_catalog_digest", "")).replace(
                "sha256:", "", 1
            ),
            effective_catalog_digest="0" * 64,
            root_binding=root_binding,
            tools=tools,
            resource_policy=dict(resource_policy or RESOURCE_POLICY_DEFAULTS),
        )
        candidate = descriptor.with_effective_catalog(descriptor.computed_effective_catalog_digest())
        candidate.validate()
        return candidate

    @classmethod
    def from_payload(cls, value: Mapping[str, Any]) -> "NativeServiceDescriptorV1":
        _require(isinstance(value, Mapping), "descriptor_shape", type(value).__name__)
        _require(set(value) == DESCRIPTOR_KEYS, "descriptor_keys", ",".join(sorted(value)))
        catalogs = value["catalogs"]
        identity = value["identity"]
        _require(isinstance(catalogs, Mapping) and set(catalogs) == CATALOG_KEYS, "catalogs_shape")
        _require(isinstance(identity, Mapping) and set(identity) == IDENTITY_KEYS, "identity_shape")
        tools = value["tools"]
        _require(isinstance(tools, (list, tuple)), "tools_shape", type(tools).__name__)
        descriptor = cls(
            identity_name=str(identity["name"]),
            identity_version=str(identity["version"]),
            artifact=NativeArtifactIdentityV1.from_payload(value["artifact"]),
            protocol=NativeProtocolIdentityV1.from_payload(value["protocol"]),
            source_catalog_digest=str(catalogs["source"]),
            implemented_catalog_digest=str(catalogs["implemented"]),
            effective_catalog_digest=str(catalogs["effective"]),
            root_binding=str(value["root_binding"]),
            tools=tuple(NativeToolContributionV1.from_payload(item) for item in tools),
            resource_policy=_resource_policy(value["resource_policy"]),
        )
        descriptor.validate()
        return descriptor

    # -- derived values ----------------------------------------------------

    def payload(self) -> dict[str, Any]:
        return {
            "artifact": self.artifact.payload(),
            "catalogs": {
                "effective": self.effective_catalog_digest,
                "implemented": self.implemented_catalog_digest,
                "source": self.source_catalog_digest,
            },
            "identity": {"name": self.identity_name, "version": self.identity_version},
            "protocol": self.protocol.payload(),
            "resource_policy": {key: int(self.resource_policy[key]) for key in RESOURCE_POLICY_KEYS},
            "root_binding": self.root_binding,
            "tools": [tool.payload() for tool in self.tools],
        }

    def descriptor_digest(self) -> str:
        """Lowercase hex digest of the canonical descriptor body."""
        return bare_digest(self.payload())

    def descriptor_digest_prefixed(self) -> str:
        return "sha256:" + self.descriptor_digest()

    def effective_catalog(self) -> dict[str, Any]:
        return {
            "catalog_version": EFFECTIVE_CATALOG_VERSION,
            "protocol": PROTOCOL_ID,
            "tools": [
                {
                    "capability": tool.capability,
                    "name": tool.name,
                    "schema_digest": tool.schema_digest,
                    "side_effect": tool.side_effect,
                    "slot": tool.slot,
                }
                for tool in self.sorted_tools()
            ],
        }

    def computed_effective_catalog_digest(self) -> str:
        return bare_digest(self.effective_catalog())

    def check_handshake_identity(self, handshake: Mapping[str, Any]) -> None:
        """Verify the live handshake against this pinned descriptor.

        ``implemented_catalog_digest`` is a *pinned input*: N0 recomputes it from
        the handshake tool descriptors, V29 can only compare it. The artifact
        digest in the handshake is the child's self-report and is likewise not
        evidence; the executor hashes the artifact itself.
        """
        _require(handshake.get("protocol") == PROTOCOL_ID, "handshake_protocol", repr(handshake.get("protocol")))
        _require(handshake.get("status") == "ok", "handshake_status", repr(handshake.get("status")))
        _require(handshake.get("kind") == "handshake", "handshake_kind", repr(handshake.get("kind")))
        implemented = str(handshake.get("implemented_catalog_digest", "")).replace("sha256:", "", 1)
        _require(
            hmac.compare_digest(implemented, self.implemented_catalog_digest),
            "handshake_implemented_catalog_digest",
            implemented,
        )
        protocol_digest = str(handshake.get("protocol_digest", "")).replace("sha256:", "", 1)
        _require(
            hmac.compare_digest(protocol_digest, self.protocol.digest),
            "handshake_protocol_digest",
            protocol_digest,
        )
        artifact = handshake.get("artifact") or {}
        reported = str(artifact.get("artifact_digest", "")).replace("sha256:", "", 1)
        _require(
            hmac.compare_digest(reported, self.artifact.digest),
            "handshake_artifact_digest",
            reported,
        )
        tools = handshake.get("tools") or ()
        described = sorted(
            (
                (str(item.get("name")), str(item.get("schema_digest", "")).replace("sha256:", "", 1))
                for item in tools
            ),
            key=lambda pair: pair[0].encode("utf-8"),
        )
        expected = [(tool.name, tool.schema_digest) for tool in self.sorted_tools()]
        _require(described == expected, "handshake_tools", repr(described))

    def sorted_tools(self) -> tuple[NativeToolContributionV1, ...]:
        return tuple(sorted(self.tools, key=lambda contribution: contribution.name.encode("utf-8")))

    # -- Cordis derivation -------------------------------------------------

    def derived_manifest(self) -> dict[str, Any]:
        """The Cordis install manifest the SQL entry derives from this descriptor."""
        return {
            "check": {},
            "priority": 0,
            "provides": [
                {
                    "contract_version": NATIVE_CONTRACT_VERSION,
                    "descriptor": {
                        "capability": TOOL_CAPABILITY,
                        "native_service": True,
                        "schema_digest": tool.schema_digest,
                        "tool": tool.name,
                    },
                    "key": tool.slot,
                }
                for tool in self.sorted_tools()
            ],
            "requires": [],
        }

    def derived_contracts(self) -> dict[str, Any]:
        return {
            TOOL_CAPABILITY: {
                "contract_version": NATIVE_CONTRACT_VERSION,
                "handler_digest": self.descriptor_digest(),
                "replay": {"concurrent": True, "repeat": True},
            }
        }

    def contribution_descriptor_digest(self, tool_name: str) -> str:
        """Canonical digest of the contribution descriptor for one tool.

        This is the value a run pin freezes (``contributions.descriptor_digest``)
        and the value the RuntimeBinding stores as ``pinned_descriptor_digest``.
        """
        for entry in self.derived_manifest()["provides"]:
            if entry["descriptor"]["tool"] == tool_name:
                return bare_digest(entry["descriptor"])
        raise NativeContractError("tool_name", tool_name)

    def with_effective_catalog(self, digest: str) -> "NativeServiceDescriptorV1":
        return NativeServiceDescriptorV1(
            identity_name=self.identity_name,
            identity_version=self.identity_version,
            artifact=self.artifact,
            protocol=self.protocol,
            source_catalog_digest=self.source_catalog_digest,
            implemented_catalog_digest=self.implemented_catalog_digest,
            effective_catalog_digest=digest,
            root_binding=self.root_binding,
            tools=self.tools,
            resource_policy=dict(self.resource_policy),
        )

    # -- validation --------------------------------------------------------

    def validate(self) -> None:
        _require(isinstance(self.identity_name, str) and 1 <= len(self.identity_name) <= 128, "identity_name")
        _require(isinstance(self.identity_version, str) and 1 <= len(self.identity_version) <= 64, "identity_version")
        self.artifact.validate()
        self.protocol.validate()
        for name, digest in (
            ("source_catalog_digest", self.source_catalog_digest),
            ("implemented_catalog_digest", self.implemented_catalog_digest),
            ("effective_catalog_digest", self.effective_catalog_digest),
        ):
            _require(is_hex64(digest), f"{name}", repr(digest))
        _require(
            isinstance(self.root_binding, str) and 1 <= len(self.root_binding) <= 128,
            "root_binding",
            repr(self.root_binding),
        )
        for label, value in (
            ("identity_name", self.identity_name),
            ("identity_version", self.identity_version),
            ("root_binding", self.root_binding),
            ("artifact_signer", self.artifact.signer),
        ):
            _require(not has_control_character(value), "control_character", label)
        _require(isinstance(self.tools, tuple), "tools_shape", type(self.tools).__name__)
        _require(len(self.tools) == len(TOOL_NAMES), "tools_count", str(len(self.tools)))
        seen: list[str] = []
        for tool in self.tools:
            tool.validate()
            _require(tool.name not in seen, "tools_duplicate", tool.name)
            seen.append(tool.name)
        _require(tuple(seen) == TOOL_NAMES, "tools_missing", ",".join(seen))
        policy = _resource_policy(self.resource_policy)
        _require(policy == dict(self.resource_policy), "resource_policy_copy")
        _require(
            self.effective_catalog_digest == self.computed_effective_catalog_digest(),
            "effective_catalog_digest",
            f"declared={self.effective_catalog_digest} computed={self.computed_effective_catalog_digest()}",
        )

    def check_approval(self, approval: "NativeServiceApprovalV1") -> None:
        """Refuse a descriptor whose identity differs from the approved artifact."""
        approval.validate()
        _require(approval.state == "active", "approval_state", approval.state)
        _require(
            hmac.compare_digest(approval.artifact_digest, self.artifact.digest),
            "approval_artifact_digest",
        )
        _require(approval.artifact_size_bytes == self.artifact.size_bytes, "approval_artifact_size")
        _require(approval.platform == self.artifact.platform, "approval_platform", approval.platform)
        _require(approval.signer == self.artifact.signer, "approval_signer", approval.signer)
        _require(
            hmac.compare_digest(approval.protocol_digest, self.protocol.digest),
            "approval_protocol_digest",
        )
        _require(
            hmac.compare_digest(approval.implemented_catalog_digest, self.implemented_catalog_digest),
            "approval_implemented_catalog_digest",
        )
        _require(
            hmac.compare_digest(approval.source_catalog_digest, self.source_catalog_digest),
            "approval_source_catalog_digest",
        )


@dataclass(frozen=True)
class NativeServiceApprovalV1:
    """Host-owned artifact approval: the only admission ticket N1 accepts."""

    approval_id: str
    artifact_digest: str
    artifact_size_bytes: int
    platform: str
    signer: str
    protocol_digest: str
    implemented_catalog_digest: str
    source_catalog_digest: str
    trust_class: str = TARGET_TRUST_CLASS
    state: str = "active"

    def validate(self) -> None:
        _require(is_hex64(self.artifact_digest), "approval_artifact_digest")
        _require(type(self.artifact_size_bytes) is int and self.artifact_size_bytes > 0, "approval_artifact_size")
        _require(self.platform in PLATFORMS, "approval_platform", repr(self.platform))
        _require(isinstance(self.signer, str) and 1 <= len(self.signer) <= 128, "approval_signer")
        _require(is_hex64(self.protocol_digest), "approval_protocol_digest")
        _require(is_hex64(self.implemented_catalog_digest), "approval_implemented_catalog_digest")
        _require(is_hex64(self.source_catalog_digest), "approval_source_catalog_digest")
        _require(self.trust_class in TRUST_CLASSES, "approval_trust_class", repr(self.trust_class))
        _require(self.state in ("active", "revoked"), "approval_state", repr(self.state))

    def payload(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "artifact_digest": self.artifact_digest,
            "artifact_size_bytes": self.artifact_size_bytes,
            "implemented_catalog_digest": self.implemented_catalog_digest,
            "platform": self.platform,
            "protocol": PROTOCOL_ID,
            "protocol_digest": self.protocol_digest,
            "signer": self.signer,
            "source_catalog_digest": self.source_catalog_digest,
            "state": self.state,
            "trust_class": self.trust_class,
            "v": PAYLOAD_VERSION,
        }


@dataclass(frozen=True)
class NativeServiceInstallPayloadV1:
    """The exact wire body of ``install_native_v1``."""

    install_id: str
    fiber_id: str
    approval_id: str
    identity: str
    version: str
    scope: Mapping[str, Any]
    owner: Mapping[str, Any] | None
    descriptor: NativeServiceDescriptorV1

    def payload(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "descriptor": self.descriptor.payload(),
            "fiber_id": self.fiber_id,
            "identity": self.identity,
            "install_id": self.install_id,
            "owner": self.owner,
            "scope": dict(self.scope),
            "v": PAYLOAD_VERSION,
            "version": self.version,
        }

    def validate(self) -> None:
        _require(is_uuid_text(self.install_id), "install_id", repr(self.install_id))
        _require(is_uuid_text(self.fiber_id), "fiber_id", repr(self.fiber_id))
        _require(is_uuid_text(self.approval_id), "approval_id", repr(self.approval_id))
        _require(isinstance(self.identity, str) and 1 <= len(self.identity) <= 128, "identity")
        _require(isinstance(self.version, str) and 1 <= len(self.version) <= 64, "version")
        self.descriptor.validate()

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.payload())


def effective_catalog_from_tools(tools: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Recompute the effective catalogue from a stored tool array (SQL mirror)."""
    ordered = sorted(
        (
            {
                "capability": str(item["capability"]),
                "name": str(item["name"]),
                "schema_digest": str(item["schema_digest"]),
                "side_effect": str(item["side_effect"]),
                "slot": str(item["slot"]),
            }
            for item in tools
        ),
        key=lambda item: item["name"].encode("utf-8"),
    )
    return {
        "catalog_version": EFFECTIVE_CATALOG_VERSION,
        "protocol": PROTOCOL_ID,
        "tools": ordered,
    }


__all__ = [
    "ARTIFACT_KIND",
    "ARTIFACT_KINDS",
    "DESCRIPTOR_KEYS",
    "EFFECTIVE_CATALOG_VERSION",
    "NATIVE_CONTRACT_VERSION",
    "NativeArtifactIdentityV1",
    "NativeContractError",
    "NativeProtocolIdentityV1",
    "NativeServiceApprovalV1",
    "NativeServiceDescriptorV1",
    "NativeServiceInstallPayloadV1",
    "NativeToolContributionV1",
    "PAYLOAD_VERSION",
    "PLATFORMS",
    "PROTOCOL_ID",
    "PROTOCOL_VERSION",
    "RESOURCE_POLICY_DEFAULTS",
    "RESOURCE_POLICY_HARD_BOUNDS",
    "RESOURCE_POLICY_KEYS",
    "TARGET_PLATFORM",
    "TARGET_TRUST_CLASS",
    "TOOL_CAPABILITY",
    "TOOL_NAMES",
    "TOOL_NAME_TO_SLOT",
    "TOOL_SLOTS",
    "TRUST_CLASSES",
    "bare_digest",
    "effective_catalog_from_tools",
    "has_control_character",
    "is_hex64",
    "is_uuid_text",
    "sha256_digest",
]
