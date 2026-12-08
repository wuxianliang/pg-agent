#!/usr/bin/env python3
"""Validation bundle loading for the W9 Lane E consistency validator."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .common import is_safe_repo_relative

CORE_ARTIFACTS = [
    "evidence_map",
    "failure_register",
    "open_gap_registry",
    "contradiction_annotations",
    "integration_debt_delta",
    "source_pins",
    "verdict",
    "decisions",
    "next_steps",
    "index",
    "summary",
]
OPTIONAL_ARTIFACTS = ["handoff"]
INPUT_ARTIFACTS = [
    "lane_a_inventory",
    "lane_a_source_pins",
    "decision_record_support",
    "integration_debt_append_result",
    "lane_d_verdict_input",
]


@dataclass
class ValidationBundle:
    root: Path
    run_id: str
    artifact_paths: dict[str, str]
    documents: dict[str, dict[str, Any]] = field(default_factory=dict)
    text_documents: dict[str, str] = field(default_factory=dict)
    verdict_md_path: str | None = None
    readme_path: str | None = None
    handoff_path: str | None = None
    dry_run: bool = False
    dry_run_outputs: list[str] = field(default_factory=list)
    written_paths: list[str] = field(default_factory=list)
    load_errors: list[str] = field(default_factory=list)
    fixture_label: str | None = None

    def doc(self, name: str) -> dict[str, Any] | None:
        return self.documents.get(name)

    def path(self, name: str) -> str | None:
        return self.artifact_paths.get(name)

    def text(self, name: str) -> str | None:
        return self.text_documents.get(name)


def load_json_document(root: Path, rel: str, name: str, errors: list[str]) -> dict[str, Any] | None:
    if not is_safe_repo_relative(rel):
        errors.append(f"{name}: unsafe artifact path {rel!r}")
        return None
    path = root / rel
    if not path.exists():
        errors.append(f"{name}: missing required JSON artifact {rel}")
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"{name}: unreadable or malformed JSON artifact {rel}: {exc}")
        return None
    if not isinstance(value, dict):
        errors.append(f"{name}: JSON artifact is not an object {rel}")
        return None
    return value


def load_text_document(root: Path, rel: str, name: str, errors: list[str], required: bool = True) -> str | None:
    if not is_safe_repo_relative(rel):
        errors.append(f"{name}: unsafe text path {rel!r}")
        return None
    path = root / rel
    if not path.exists():
        if required:
            errors.append(f"{name}: missing required text artifact {rel}")
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"{name}: unreadable text artifact {rel}: {exc}")
        return None


def load_bundle(
    root: Path,
    run_id: str,
    artifact_paths: dict[str, str],
    *,
    verdict_md_path: str | None = None,
    readme_path: str | None = None,
    handoff_path: str | None = None,
    dry_run: bool = False,
    dry_run_outputs: list[str] | None = None,
    written_paths: list[str] | None = None,
    fixture_label: str | None = None,
) -> ValidationBundle:
    errors: list[str] = []
    documents: dict[str, dict[str, Any]] = {}
    for name, rel in artifact_paths.items():
        loaded = load_json_document(root, rel, name, errors)
        if loaded is not None:
            documents[name] = loaded
    texts: dict[str, str] = {}
    if verdict_md_path:
        loaded_text = load_text_document(root, verdict_md_path, "verdict_md", errors)
        if loaded_text is not None:
            texts["verdict_md"] = loaded_text
    if readme_path:
        loaded_readme = load_text_document(root, readme_path, "readme", errors, required=False)
        if loaded_readme is not None:
            texts["readme"] = loaded_readme
    return ValidationBundle(
        root=root,
        run_id=run_id,
        artifact_paths=dict(artifact_paths),
        documents=documents,
        text_documents=texts,
        verdict_md_path=verdict_md_path,
        readme_path=readme_path,
        handoff_path=handoff_path,
        dry_run=dry_run,
        dry_run_outputs=list(dry_run_outputs or []),
        written_paths=list(written_paths or []),
        load_errors=errors,
        fixture_label=fixture_label,
    )
