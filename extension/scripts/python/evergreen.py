#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 scf-12 and the sdd-evergreen contributors
"""sdd-evergreen: keep Spec-Driven Development documents evergreen.

Evergreen documents describe the current state only. History lives in
dedicated artifacts: decision records (ADRs), the changelog, per-feature
clarification logs, and git.

This module is a dependency-free CLI (Python 3.9+, standard library only)
used by the Spec Kit extension commands and by the coding-agent runtime
hook. Subcommands:

    scaffold   Create the evergreen layout (idempotent).
    lint       Check documents against the evergreen rules.
    guard      Runtime hook: lint the file a coding agent just wrote.
    normalize  Move generated history out of evergreen documents, then lint.
    context    Print the living-spec and decision indexes for the agent.
    adr        Create ADRs, change ADR status, list ADRs.
    changelog  Add an entry to the Unreleased section of CHANGELOG.md.
    index      Regenerate the living-spec and decision indexes.
    paths      Print the configured project paths as JSON.
    repair-skills  Restore Spec Kit skill settings that a preset change resets.
"""

from __future__ import annotations

import argparse
import copy
import datetime as _dt
import json
import os
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

__version__ = "0.2.1"

EXTENSION_ID = "evergreen"
SCRIPT_DIR = Path(__file__).resolve().parent
EXTENSION_DIR = SCRIPT_DIR.parent.parent
TEMPLATES_DIR = EXTENSION_DIR / "templates"

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_PATHS: Dict[str, str] = {
    "living_specs": "docs/specs",
    "decisions": "docs/decisions",
    "history": "docs/history",
    "changelog": "CHANGELOG.md",
    "features": "specs",
    "constitution": ".specify/memory/constitution.md",
    # Project templates that take precedence over the ones in the extension.
    # Outside the extension folder, which Spec Kit replaces on every upgrade.
    "templates": ".specify/evergreen/templates",
}


def default_scopes(paths: Dict[str, str]) -> Dict[str, List[str]]:
    """Default scope globs plus the globs that cover the configured ``paths``."""
    scopes = {
        # Append-only or record-keeping artifacts. Never linted.
        "history": [
            "CHANGELOG.md",
            "docs/decisions/**",
            "docs/history/**",
            "specs/*/clarifications.md",
            "specs/*/research.md",
            "specs/*/checklists/**",
            ".specify/templates/**",
            ".specify/extensions/**",
            ".specify/presets/**",
            ".specify/workflows/**",
            ".claude/**",
            ".github/**",
            "node_modules/**",
        ],
        # Current-state documents: every rule is an error.
        "strict": [
            "docs/**/*.md",
            ".specify/memory/**/*.md",
            "README.md",
            "CLAUDE.md",
            "AGENTS.md",
        ],
        # Feature artifacts: history sections and revision markers are
        # errors; time-anchored wording is a warning.
        "feature": [
            "specs/**/*.md",
        ],
    }
    features = paths["features"]
    derived = {
        "history": [
            paths["changelog"],
            f"{paths['decisions']}/**",
            f"{paths['history']}/**",
            f"{features}/*/clarifications.md",
            f"{features}/*/research.md",
            f"{features}/*/checklists/**",
        ],
        "strict": [f"{paths['living_specs']}/**/*.md", paths["constitution"]],
        "feature": [f"{features}/**/*.md"],
    }
    for name, patterns in derived.items():
        for pattern in patterns:
            if pattern not in scopes[name] and not matches_any(pattern.replace("*", "x"), scopes[name]):
                scopes[name].append(pattern)
    return scopes


DEFAULT_CONFIG: Dict[str, Any] = {
    "paths": dict(DEFAULT_PATHS),
    # Agent instruction files that receive the evergreen rules block.
    # "auto" picks the file for the active Spec Kit integration.
    "agent_files": "auto",
    # Built-in language packs enabled in addition to English, e.g. "es".
    "language": [],
    "scopes": {},  # filled with default_scopes() below
    "rules": {
        # Set a rule to "off", "warning" or "error" to override the profile
        # severity, e.g. EG003: "off".
    },
    # Extra regular expressions per rule: EG001 (whole heading), EG002, EG003.
    "extra_patterns": {},
    # Extra regular expressions treated as EG003; same as extra_patterns.EG003.
    "extra_temporal_patterns": [],
    # Regular expressions; matching lines are never reported.
    "allow_patterns": [],
    # ADR status words mapped to the canonical English status.
    "status_aliases": {},
}

CONFIG_RELATIVE_PATHS = (
    ".specify/extensions/evergreen/evergreen-config.yml",
    ".specify/extensions/evergreen/local-config.yml",
)


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _parse_scalar(raw: str) -> Any:
    text = raw.strip()
    if text == "":
        return None
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        inner = text[1:-1]
        if text[0] == '"':
            # Decode escape by escape: decoding the whole string would garble accents.
            return re.sub(
                r"\\(?:u[0-9A-Fa-f]{4}|x[0-9A-Fa-f]{2}|[\x00-\x7f])",
                lambda m: "/" if m.group(0) == "\\/" else m.group(0).encode("ascii").decode("unicode_escape"),
                inner,
            )
        return inner.replace("''", "'")
    lowered = text.lower()
    if lowered in ("true", "yes", "on"):
        return True
    if lowered in ("false", "no", "off"):
        return False
    if lowered in ("null", "~"):
        return None
    if text == "[]":
        return []
    if text == "{}":
        return {}
    if text.startswith("[") and text.endswith("]"):
        return [_parse_scalar(part) for part in _split_flow(text[1:-1])]
    if text.startswith(("[", "{")):
        raise ValueError(f"Unsupported or unterminated flow collection: {text!r}")
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _split_flow(body: str) -> List[str]:
    parts: List[str] = []
    current = ""
    quote: Optional[str] = None
    for char in body:
        if quote:
            current += char
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
            current += char
        elif char == ",":
            parts.append(current)
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current)
    return [part for part in (p.strip() for p in parts) if part]


def _strip_comment(line: str) -> str:
    quote: Optional[str] = None
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1] in " \t"):
            return line[:index].rstrip()
    return line.rstrip()


def parse_simple_yaml(text: str) -> Any:
    """Parse the YAML subset used by evergreen config files.

    Supports nested block mappings, block lists of scalars or mappings,
    comments, quoted strings, booleans, integers and simple flow lists.
    PyYAML is used instead when it is importable.
    """
    lines: List[Tuple[int, str]] = []
    for raw in text.splitlines():
        cleaned = _strip_comment(raw)
        if not cleaned.strip() or cleaned.strip() == "---":
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        lines.append((indent, cleaned.strip()))

    def parse_block(index: int, indent: int) -> Tuple[Any, int]:
        if index >= len(lines):
            return None, index
        if lines[index][1].startswith("- ") or lines[index][1] == "-":
            return parse_list(index, lines[index][0])
        return parse_map(index, lines[index][0])

    def parse_list(index: int, indent: int) -> Tuple[List[Any], int]:
        items: List[Any] = []
        while (
            index < len(lines)
            and lines[index][0] == indent
            and (lines[index][1].startswith("- ") or lines[index][1] == "-")
        ):
            content = lines[index][1][1:].strip()
            index += 1
            if not content:
                value, index = parse_block(index, indent + 1)
                items.append(value)
            elif re.match(r"^[^\"'\[{][^:]*:(\s|$)", content):
                # Inline mapping start inside a list item.
                key, _, rest = content.partition(":")
                item: Dict[str, Any] = {}
                if rest.strip():
                    item[key.strip()] = _parse_scalar(rest)
                else:
                    value, index = parse_block(index, indent + 2)
                    item[key.strip()] = value
                if index < len(lines) and lines[index][0] > indent:
                    more, index = parse_map(index, lines[index][0])
                    item.update(more)
                items.append(item)
            else:
                items.append(_parse_scalar(content))
        return items, index

    def parse_map(index: int, indent: int) -> Tuple[Dict[str, Any], int]:
        mapping: Dict[str, Any] = {}
        while index < len(lines) and lines[index][0] == indent:
            content = lines[index][1]
            if content.startswith("- "):
                break
            key, sep, rest = content.partition(":")
            if not sep:
                raise ValueError(f"Invalid config line: {content!r}")
            key = key.strip().strip("\"'")
            index += 1
            if rest.strip():
                mapping[key] = _parse_scalar(rest)
            elif index < len(lines) and lines[index][0] > indent:
                mapping[key], index = parse_block(index, lines[index][0])
            elif index < len(lines) and lines[index][0] == indent and lines[index][1].startswith("- "):
                mapping[key], index = parse_list(index, indent)
            else:
                mapping[key] = None
        return mapping, index

    if not lines:
        return {}
    value, _ = parse_block(0, lines[0][0])
    return value


def _validate_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Reset keys whose type does not match the defaults, with a warning."""

    def warn(key: str) -> None:
        print(f"sdd-evergreen: ignoring invalid config value for {key!r}", file=sys.stderr)

    def valid_regexes(key: str, patterns: List[str]) -> List[str]:
        valid = []
        for pattern in patterns:
            try:
                re.compile(pattern, _I)
            except re.error as exc:
                print(f"sdd-evergreen: ignoring invalid pattern in {key!r}: {pattern!r}: {exc}", file=sys.stderr)
                continue
            valid.append(pattern)
        return valid

    def is_string_list(value: Any) -> bool:
        return isinstance(value, list) and all(isinstance(v, str) for v in value)

    for key, default in DEFAULT_CONFIG.items():
        value = config.get(key)
        if key == "language":
            languages = [value] if isinstance(value, str) else value
            if not is_string_list(languages):
                warn(key)
                languages = []
            for name in languages:
                if name != "en" and name not in LANGUAGE_PACKS:
                    known = ", ".join(["en", *sorted(LANGUAGE_PACKS)])
                    print(f"sdd-evergreen: unknown language {name!r}; available: {known}", file=sys.stderr)
            config[key] = [name for name in languages if name in LANGUAGE_PACKS]
        elif key == "agent_files":
            if not (isinstance(value, str) or (isinstance(value, list) and all(isinstance(v, str) for v in value))):
                warn(key)
                config[key] = copy.deepcopy(default)
        elif isinstance(default, dict):
            if not isinstance(value, dict):
                warn(key)
                config[key] = copy.deepcopy(default)
                continue
            for sub_key, sub_value in list(value.items()):
                expected = default.get(sub_key)
                if key == "paths":
                    if not isinstance(sub_value, str) or not _clean_path(sub_value):
                        warn(f"{key}.{sub_key}")
                        value[sub_key] = expected
                    else:
                        value[sub_key] = _clean_path(sub_value)
                elif key == "extra_patterns":
                    if sub_key not in EXTENSIBLE_RULES or not is_string_list(sub_value):
                        warn(f"{key}.{sub_key}")
                        del value[sub_key]
                    else:
                        value[sub_key] = valid_regexes(f"{key}.{sub_key}", sub_value)
                elif key == "status_aliases" and sub_value not in ADR_STATUSES:
                    warn(f"{key}.{sub_key}")
                    del value[sub_key]
                elif key == "scopes" and not (
                    isinstance(sub_value, list) and all(isinstance(v, str) for v in sub_value)
                ):
                    warn(f"{key}.{sub_key}")
                    value[sub_key] = copy.deepcopy(expected) if expected is not None else []
            for sub_key, sub_default in default.items():
                value.setdefault(sub_key, copy.deepcopy(sub_default))
        elif isinstance(default, list):
            if not is_string_list(value):
                warn(key)
                config[key] = copy.deepcopy(default)
            else:
                config[key] = valid_regexes(key, value)
    return config


def _clean_path(value: str) -> str:
    cleaned = value.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.rstrip("/")


def load_yaml(text: str) -> Any:
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text)
    except ImportError:
        return parse_simple_yaml(text)


def load_config(root: Path) -> Dict[str, Any]:
    config = copy.deepcopy(DEFAULT_CONFIG)
    scope_layers: List[Tuple[bool, Dict[str, Any]]] = []
    for relative in CONFIG_RELATIVE_PATHS:
        path = root / relative
        if not path.is_file():
            continue
        try:
            data = load_yaml(path.read_text(encoding="utf-8")) or {}
        except Exception as exc:
            print(f"sdd-evergreen: ignoring unreadable config {relative}: {exc}", file=sys.stderr)
            continue
        if isinstance(data, dict):
            # Lists in user config replace defaults, except scope lists,
            # which extend them unless "replace_scopes: true" is set.
            replace_scopes = bool(data.pop("replace_scopes", False))
            scopes = data.pop("scopes", None)
            if scopes is not None and not isinstance(scopes, dict):
                print("sdd-evergreen: ignoring invalid config value for 'scopes'", file=sys.stderr)
            config = _deep_merge(config, data)
            if isinstance(scopes, dict):
                scope_layers.append((replace_scopes, scopes))

    # The default globs follow the configured paths, so they are computed once
    # every file is merged; the scope lists of the files apply on top.
    configured = config["paths"] if isinstance(config.get("paths"), dict) else {}
    paths = dict(DEFAULT_PATHS)
    for key in DEFAULT_PATHS:
        value = configured.get(key)
        if isinstance(value, str) and _clean_path(value):
            paths[key] = _clean_path(value)
    config["scopes"] = default_scopes(paths)
    for replace_scopes, scopes in scope_layers:
        for name, patterns in scopes.items():
            if not (isinstance(patterns, list) and all(isinstance(p, str) for p in patterns)):
                print(f"sdd-evergreen: ignoring invalid config value for 'scopes.{name}'", file=sys.stderr)
                continue
            if replace_scopes or name not in config["scopes"]:
                config["scopes"][name] = list(patterns)
            else:
                config["scopes"][name] += [p for p in patterns if p not in config["scopes"][name]]
    return _validate_config(config)


# ---------------------------------------------------------------------------
# Paths and scopes
# ---------------------------------------------------------------------------

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}


def find_project_root(start: Optional[Path] = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".specify").is_dir():
            return candidate
    return current


_GLOB_CACHE: Dict[str, re.Pattern[str]] = {}


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    cached = _GLOB_CACHE.get(pattern)
    if cached is not None:
        return cached
    regex = ""
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if pattern.startswith("**/", index):
            regex += "(?:.*/)?"
            index += 3
            continue
        if pattern.startswith("**", index):
            regex += ".*"
            index += 2
            continue
        if char == "*":
            regex += "[^/]*"
        elif char == "?":
            regex += "[^/]"
        else:
            regex += re.escape(char)
        index += 1
    compiled = re.compile(f"^{regex}$")
    _GLOB_CACHE[pattern] = compiled
    return compiled


def matches_any(relative: str, patterns: Iterable[str]) -> bool:
    return any(glob_to_regex(p).match(relative) for p in patterns)


def classify(relative: str, config: Dict[str, Any]) -> Optional[str]:
    """Return "strict", "feature" or None (exempt / out of scope)."""
    relative = relative.replace("\\", "/")
    if relative.startswith("./"):
        relative = relative[2:]
    if not relative.lower().endswith((".md", ".markdown")):
        return None
    scopes = config["scopes"]
    if matches_any(relative, scopes.get("history", [])):
        return None
    if matches_any(relative, scopes.get("strict", [])):
        return "strict"
    if matches_any(relative, scopes.get("feature", [])):
        return "feature"
    return None


DEFAULT_CONFIG["scopes"] = default_scopes(DEFAULT_PATHS)


def scope_problems(config: Dict[str, Any]) -> List[str]:
    """Configured paths whose scope does not match their role."""
    paths = config["paths"]
    expected = (
        ("decisions", f"{paths['decisions']}/0001-x.md", None),
        ("history", f"{paths['history']}/x.md", None),
        ("changelog", paths["changelog"], None),
        ("living_specs", f"{paths['living_specs']}/x.md", "strict"),
        ("features", f"{paths['features']}/001-x/spec.md", "feature"),
    )
    problems = []
    for key, sample, scope in expected:
        actual = classify(sample, config)
        if actual != scope:
            problems.append(
                f"paths.{key} ({paths[key]}) has scope {actual or 'history'}, expected {scope or 'history'}; "
                "adjust paths or scopes in evergreen-config.yml"
            )
    return problems


def iter_markdown_files(root: Path) -> Iterable[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name.lower().endswith((".md", ".markdown")):
                yield Path(dirpath) / name


def relpath(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------


@dataclass
class Rule:
    id: str
    name: str
    message: str
    hint: str


RULES: Dict[str, Rule] = {
    "EG001": Rule(
        "EG001",
        "history-section",
        "History section inside an evergreen document",
        "Move the history out: decisions to {{DECISIONS}}/ (ADR), release notes to "
        "{{CHANGELOG}}, clarification Q&A to <feature>/clarifications.md. Keep only "
        "the resulting current-state statements here.",
    ),
    "EG002": Rule(
        "EG002",
        "revision-marker",
        "Revision marker or change log entry",
        "Rewrite the statement as the current state and drop the marker; git and "
        "{{CHANGELOG}} already record when and how it changed.",
    ),
    "EG003": Rule(
        "EG003",
        "time-anchored-language",
        "Time-anchored language",
        "Describe what is true now, without reference to earlier or later states "
        "(see Google developer documentation style guide: timeless documentation).",
    ),
    "EG004": Rule(
        "EG004",
        "struck-text",
        "Struck-through text keeps obsolete content in the document",
        "Delete the obsolete text. If the change matters, record why in an ADR.",
    ),
    "EG005": Rule(
        "EG005",
        "embedded-change-report",
        "Embedded change report",
        "Run the evergreen normalize command, which moves the report to {{HISTORY}}/.",
    ),
    "EG006": Rule(
        "EG006",
        "adr-status",
        "Decision record without a recognized status",
        "Set the status with `evergreen.sh adr status <number> <status>`, map the word in "
        "status_aliases, or run `evergreen.sh adr migrate` to move body metadata to front matter.",
    ),
}

PROFILE_SEVERITY: Dict[str, Dict[str, str]] = {
    "strict": {"EG001": "error", "EG002": "error", "EG003": "error", "EG004": "error", "EG005": "error"},
    "feature": {"EG001": "error", "EG002": "error", "EG003": "warning", "EG004": "error", "EG005": "error"},
}

_I = re.IGNORECASE

HISTORY_HEADING = re.compile(
    r"^(?:the\s+)?(?:"
    r"change\s?log|changes\s+log|change\s+history|revision\s+history|version\s+history|"
    r"document\s+history|history|revisions?|amendments?(?:\s+(?:log|history))?|"
    r"update\s+log|updates|what'?s\s+new|release\s+notes|"
    r"clarifications?(?:\s+log)?|session\s+\d{4}-\d{2}-\d{2}|"
    r"decision\s+log|decisions\s+log|previous\s+versions?|sync\s+impact\s+report|"
    r"(?:changes?|updates?)\s+(?:since|from|in)\s+.+"
    r")$",
    _I,
)

# Not reported in table rows, where an emphasized word is a cell value.
EMPHASIZED_TAG = "emphasized change tag"

REVISION_MARKERS: List[Tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?last\s+(?:updated|modified|revised|edited|changed|amended)\b",
            _I,
        ),
        "last-updated marker",
    ),
    (
        re.compile(
            r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?(?:updated|modified|revised|edited|changed)(?:\s+on)?"
            r"(?:\*\*|__)?\s*:\s*(?:\*\*|__)?(?:\d{4}-\d{2}-\d{2}|[a-z]+ \d{1,2},? \d{4})",
            _I,
        ),
        "dated revision marker",
    ),
    (
        re.compile(
            r"^\s*(?:[-*+>]\s+)?(?:\*\*|__)?(?:update|edit|revision|erratum)(?:\s+\d+)?(?:\*\*|__)?\s*:",
            _I,
        ),
        "revision note",
    ),
    (
        re.compile(
            r"[(\[](?:updated|new|changed|added|removed|revised|deprecated|edited|modified)"
            r"(?:\s+(?:in|on|at)\s+[^)\]]{1,40})?[)\]]",
            _I,
        ),
        "inline change tag",
    ),
    (
        re.compile(
            r"^\s*(?:[-*+]\s+)?(?:\*\*|__)(?:new|updated|changed|deprecated|removed)(?:\*\*|__)"
            r"|(?:\*\*|__)(?:new|updated|changed|deprecated|removed)(?:\*\*|__)\s*[:\-–—]",
            _I,
        ),
        EMPHASIZED_TAG,
    ),
    (re.compile(r"\b(?:NEW|UPDATED|CHANGED)\b\s*:"), "change label"),
    (re.compile(r"^\s*[-*+]\s*Q:\s.*(?:→|->)\s*A:", _I), "clarification log entry"),
    (re.compile(r"\bv\d+(?:\.\d+)*\s*(?:→|->)\s*v?\d", _I), "version transition"),
    (re.compile(r"^\s*(?:[-*+]\s+)?version\s+change\s*:", _I), "version transition"),
]

USED_TO = (
    r"(?<!\bis )(?<!\bare )(?<!\bbe )(?<!\bwas )(?<!\bwere )(?<!\bbeen )(?<!\bbeing )"
    r"\bused to (?:be|have|support|use|require|return|store|call|run|live|work|handle|point)\b"
)

TEMPORAL_PATTERNS: List[Tuple[str, str]] = [
    (
        r"\b(?:currently|now) (?:supports?|uses?|requires?|has|have|returns?|handles?|includes?|accepts?|allows?|stores?|runs?|lives?|points?|defaults?)\b",
        "relative to an earlier state",
    ),
    (
        r"\bas of (?:this writing|writing|today|now|v?\d|version|release|this|the (?:current|latest)|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)",
        "anchored to a point in time",
    ),
    (
        r"\b(?:at the time of writing|at the moment|at this time|at present|for now|for the time being)\b",
        "anchored to a point in time",
    ),
    (
        r"\bno longer (?:supports?|uses?|requires?|needed|necessary|used|exists?|applies|relevant|recommended|maintained|the case)\b",
        "relative to an earlier state",
    ),
    (USED_TO, "relative to an earlier state"),
    (
        r"\bpreviously,|\b(?:was|were|had been) previously\b|\bpreviously (?:used|supported|required|named|called|known as|stored|returned|handled|implemented|defined|specified)\b",
        "relative to an earlier state",
    ),
    (r"\bformerly\b", "relative to an earlier state"),
    (
        r"\boriginally (?:planned|designed|implemented|specified|named|called|used|intended|defined)\b",
        "relative to an earlier state",
    ),
    (r"\b(?:going forward|from now on|moving forward)\b", "relative to a later state"),
    (
        r"\b(?:in|for|until) (?:a |the )?(?:future|later|upcoming|next) (?:versions?|releases?|iterations?|phases?|milestones?|sprints?|updates?)\b|\bfuture work\b|\b(?:will|to) (?:eventually|soon)\b",
        "anticipates a later state",
    ),
    (
        r"\bnot yet (?:implemented|supported|decided|defined|designed|specified)\b|\b(?:implemented|supported|decided) yet\b",
        "anticipates a later state",
    ),
    (
        r"\b(?:newly|recently) (?:added|introduced|changed|updated|created|renamed|deprecated|removed)\b",
        "relative to an earlier state",
    ),
    (
        r"\b(?:added|introduced|deprecated|removed|changed|renamed) (?:in|since) (?:v(?:ersion)?\s?\d|release \S+|sprint \S+|iteration \S+|phase \d+|feature \d+)",
        "version history",
    ),
    (r"\bsince v(?:ersion)?\s?\d", "version history"),
    (
        r"\b(?:in|from) (?:the )?(?:previous|prior|earlier|last) (?:version|release|iteration|draft|revision)\b",
        "version history",
    ),
    (
        r"\bthe (?:old|previous|new|latest) (?:version|implementation|approach|design|behaviou?r|api|flow|spec|specification|model|schema|logic)\b",
        "relative to another version",
    ),
    (
        r"\b(?:this|the) (?:requirement|spec|specification|document|section|design|approach|decision|api|endpoint|field|schema|model|behaviou?r|flow|plan|implementation) (?:was|were|has been|have been) (?:changed|replaced|renamed|removed|moved|migrated|deprecated|rewritten|reworked|redesigned|updated|revised)\b",
        "narrates a change",
    ),
    (
        r"\b(?:renamed|migrated) from\b|\b(?:was|were|has been|have been) (?:changed|switched|moved|upgraded|converted) from\b",
        "narrates a change",
    ),
    (r"\binstead of the (?:old|previous|original|earlier)\b", "relative to an earlier state"),
]

STRIKETHROUGH = re.compile(r"~~[^~\n]+~~")


@dataclass
class LanguagePack:
    """Patterns and words of one language. Matching ignores case."""

    history_headings: List[str]  # each one matches a whole heading
    revision_markers: List[Tuple[str, str]]
    temporal: List[Tuple[str, str]]
    clarifications: str  # whole heading of the clarification log section
    statuses: Dict[str, str]


_ES_MONTHS = (
    r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre|diciembre"
    r"|ene|feb|mar|abr|may|jun|jul|ago|sept?|oct|nov|dic)\b\.?"
)
_ES_DATE = (
    rf"(?:\d{{4}}-\d{{2}}|\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}|\d{{1,2}}\s+(?:de\s+)?{_ES_MONTHS}"
    rf"|{_ES_MONTHS}\s+(?:de(?:l)?\s+)?\d{{4}})"
)
_ES_CHANGED = r"(?:nuev|actualizad|modificad|cambiad|añadid|agregad|eliminad|revisad|editad|reemplazad|renombrad)[oa]s?|obsolet[oa]s?"
_ES_START = r"^\s*(?:[-*+>]\s+)?(?:\*\*|__)?"
_ES_ITEM = r"^\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+(?:\[[ x]\]\s+)?"
# "en v2", "el 2026-01-02", "en la fase 2": a version, a date or a work stage.
_ES_WHEN = (
    rf"(?:en|el|desde)\s+(?:(?:la|el)\s+)?(?:v\d|\d+\.\d|\d{{4}}\b|{_ES_DATE}|(?:[úu]ltima\s+)?versi[óo]n\b"
    r"|(?:release|sprint|iteraci[óo]n|fase|hito)\s+\S*\d)"
)
_ES_COLON = r"\s*(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*"
_ES_SUPPORTS = (
    r"(?:soportan?|admiten?|permiten?|usan?|utilizan?|requieren?|necesitan?|existen?|aplican?|incluyen?"
    r"|(?:es|son)\s+(?:necesari|compatible|posible|obligatori|recomendad)\w*|(?:está|están)\s+(?:soportad|disponible|en\s+uso)\w*)"
)

# Subjects that belong to a document or a system. Other subjects ("la tarea se
# eliminó") are events of the domain.
_ES_SUBJECT = (
    r"(?:requisitos?|especificaci(?:ón|ones)|documentos?|secci(?:ón|ones)|diseños?|enfoques?|decisi(?:ón|ones)"
    r"|apis?|endpoints?|campos?|columnas?|tablas?|esquemas?|modelos?|comportamientos?|flujos?|implementaci(?:ón|ones)"
    r"|par[áa]metros?|funci(?:ón|ones)|m[ée]todos?|m[óo]dulos?|comandos?|servicios?|dependencias?|soporte)\b"
)
# "por el usuario" names who acts in the domain; "se reemplazó por" names a replacement.
_ES_WAS_CHANGED = (
    r"se\s+(?:(?:cambi|reemplaz)(?:ó|aron)"
    r"|(?:renombr|elimin|agreg|añadi)(?:ó|aron|eron)(?!\s+por\s+(?:el|la|los|las|un|una|su|sus)\b))\b"
)

LANGUAGE_PACKS: Dict[str, LanguagePack] = {
    "es": LanguagePack(
        history_headings=[
            r"historial(?:\s+de(?:l)?\s+(?:cambios|revisiones|versiones|ediciones|actualizaciones|enmiendas|decisiones|documento))?",
            r"(?:registro|control|bit[áa]cora)\s+de\s+(?:cambios|revisiones|actualizaciones|enmiendas)",
            r"registro\s+de\s+decisiones",
            r"aclaraciones|registro\s+de\s+aclaraciones",
            r"sesi[óo]n\s+\d{4}-\d{2}-\d{2}",
            r"enmiendas",
            r"notas\s+de\s+(?:la\s+)?(?:versi[óo]n|lanzamiento)",
            r"¿?qu[ée]\s+hay\s+de\s+nuevo\??",
            r"versiones\s+(?:anteriores|previas)",
            r"(?:cambios|novedades)\s+(?:desde|en|de)\s+(?:la\s+)?(?:v(?:ersi[óo]n)?\s*\d|[úu]ltima\s+versi[óo]n).*",
        ],
        revision_markers=[
            (
                rf"{_ES_START}[úu]ltima\s+(?:actualizaci[óo]n|modificaci[óo]n|revisi[óo]n|edici[óo]n){_ES_COLON}{_ES_DATE}",
                "last-updated marker",
            ),
            (
                rf"{_ES_START}(?:actualizad|modificad|revisad|editad|cambiad)[oa](?:\s+el)?{_ES_COLON}{_ES_DATE}",
                "dated revision marker",
            ),
            (
                rf"{_ES_START}(?:nota\s+de\s+(?:actualizaci[óo]n|revisi[óo]n|edici[óo]n)|fe\s+de\s+erratas)(?:\*\*|__)?\s*:",
                "revision note",
            ),
            (
                # A bare word also names a state ("la tarea (nueva)"), so it needs
                # the start of an item, a colon, or a version or date.
                rf"{_ES_ITEM}(?:\*\*|__)?[(\[](?:{_ES_CHANGED})[)\]]|[(\[](?:{_ES_CHANGED})[)\]](?:\*\*|__)?\s*:"
                rf"|[(\[](?:{_ES_CHANGED})\s+{_ES_WHEN}[^)\]]{{0,40}}[)\]]",
                "inline change tag",
            ),
            (
                rf"{_ES_ITEM}(?:\*\*|__)(?:{_ES_CHANGED})(?:\*\*|__)"
                rf"|(?:\*\*|__)(?:{_ES_CHANGED})(?:\*\*|__)\s*[:\-–—]|(?:\*\*|__)(?:{_ES_CHANGED}):(?:\*\*|__)",
                EMPHASIZED_TAG,
            ),
            (r"(?-i:\b(?:NUEV[OA]S?|ACTUALIZAD[OA]S?|MODIFICAD[OA]S?|CAMBIAD[OA]S?)\b)\s*:", "change label"),
            (r"^\s*[-*+]\s*P:\s.*(?:→|->)\s*R:", "clarification log entry"),
            (r"^\s*(?:[-*+]\s+)?cambio\s+de\s+versi[óo]n\s*:", "version transition"),
        ],
        temporal=[
            (rf"\bya\s+no\s+(?:se\s+)?{_ES_SUPPORTS}\b", "relative to an earlier state"),
            (
                rf"\b(?:aún|todavía)\s+no\s+(?:se\s+)?(?:{_ES_SUPPORTS}\b"
                r"|(?:ha|han|está|están)\s+(?:sido\s+)?(?:implementad|soportad|definid|decidid|diseñad|especificad)\w*)",
                "anticipates a later state",
            ),
            (
                r"\b(?:por ahora|por el momento|de momento|a partir de ahora|desde ahora)\b",
                "anchored to a point in time",
            ),
            (
                r"\b(?:ahora|actualmente)\s+(?:se\s+)?(?:soporta|admite|permite|usa|utiliza|requiere|incluye|es|son|está|están|hay|tiene)n?\b",
                "relative to an earlier state",
            ),
            (
                r"\b(?:antes|anteriormente|originalmente|previamente)\s+(?:se\s+)?(?:usaba|utilizaba|llamaba|era|tenía|contaba|estaba|había)n?\b",
                "relative to an earlier state",
            ),
            (
                r"\b(?:desde entonces|hasta ahora)\b|\bde\s+(?:ahora|aquí|hoy)\s+en\s+adelante\b|(?:^|[.;]\s+)en\s+adelante,",
                "anchored to a point in time",
            ),
            # Conditions and relative clauses describe events of the domain
            # ("si se cambió el modelo"), not of the document.
            (
                r"(?<!\bsi )(?<!\bque )(?<!\bcuando )(?<!\bdonde )(?<!\bno )"
                rf"\b(?:(?:el|la|los|las|este|esta|estos|estas)\s+{_ES_SUBJECT}(?:\s+[\w.-]+){{0,3}}?"
                r"(?<!\bsi)(?<!\bque)(?<!\bcuando)(?<!\bdonde)(?<!\bno)\s+"
                rf"{_ES_WAS_CHANGED}"
                rf"|{_ES_WAS_CHANGED}\s+(?:el|la|los|las|un|una)\s+{_ES_SUBJECT})",
                "narrates a change",
            ),
            (r"\b[úu]ltima\s+(?:actualización|release|versión)\s+al\b", "anchored to a point in time"),
            (
                r"\ben\s+(?:una|la|las|el|un)\s+(?:futur[oa]s?|pr[óo]xim[oa]s?)\s+(?:versi[óo]n|versiones|release|iteraci[óo]n|fase)\b",
                "anticipates a later state",
            ),
        ],
        clarifications=r"(?:registro\s+de\s+)?aclaraciones",
        statuses={
            "aceptada": "accepted",
            "aceptado": "accepted",
            "aprobada": "accepted",
            "aprobado": "accepted",
            "propuesta": "proposed",
            "propuesto": "proposed",
            "rechazada": "rejected",
            "rechazado": "rejected",
            "obsoleta": "deprecated",
            "obsoleto": "deprecated",
            "reemplazada": "superseded",
            "reemplazado": "superseded",
            "sustituida": "superseded",
            "sustituido": "superseded",
        },
    ),
}

# Rules that accept project-specific patterns through extra_patterns.
EXTENSIBLE_RULES = ("EG001", "EG002", "EG003")
ADR_STATUSES = ("proposed", "accepted", "rejected", "deprecated", "superseded")


def language_packs(config: Dict[str, Any]) -> List[LanguagePack]:
    return [LANGUAGE_PACKS[name] for name in config.get("language") or [] if name in LANGUAGE_PACKS]


IMPACT_REPORT = re.compile(r"sync\s+impact\s+report|^\s*version\s+change\s*:", _I)
HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s+(.*?))?\s*#*\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
LINK_TARGET = re.compile(r"\]\([^)]*\)")
# [text](url), [text][ref] and "[label]: url" definitions.
LINK_TEXT = re.compile(r"\[([^\[\]]*)\](?=[(\[])|^ {0,3}\[([^\[\]]+)\](?=:\s*\S+\s*$)")
TABLE_ROW = re.compile(r"^\s*\|")
BARE_URL = re.compile(r"https?://\S+")
IGNORE_FILE = "evergreen-ignore-file"
IGNORE_LINE = "evergreen-ignore"
IGNORE_NEXT = "evergreen-ignore-next-line"


@dataclass
class Finding:
    path: str
    line: int
    column: int
    rule: str
    severity: str
    message: str
    excerpt: str
    hint: str = field(default="")

    def format(self) -> str:
        return f'{self.path}:{self.line}:{self.column}: {self.rule} [{self.severity}] {self.message}: "{self.excerpt}"'


def path_values(config: Dict[str, Any]) -> Dict[str, str]:
    """Template placeholders for the configured paths: ``{{DECISIONS}}`` and so on."""
    return {key.upper(): value for key, value in config["paths"].items()}


def rule_hints(config: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    values = path_values(config or DEFAULT_CONFIG)
    return {rule.id: render(rule.hint, values) for rule in RULES.values()}


def _mask(text: str) -> str:
    """Blank out inline code, link targets and URLs, keeping column offsets."""

    def blank(match: re.Match[str]) -> str:
        return " " * len(match.group(0))

    text = INLINE_CODE.sub(blank, text)
    text = LINK_TARGET.sub(lambda m: "]" + " " * (len(m.group(0)) - 1), text)
    return BARE_URL.sub(blank, text)


def _clean_heading(text: str) -> str:
    text = re.sub(r"[*_`]", "", text or "")
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", text.strip())
    return text.strip().rstrip(":").strip()


PROJECT_PATTERN = "project-specific pattern"


def extra_patterns(config: Dict[str, Any], rule_id: str) -> List[Tuple[re.Pattern[str], str]]:
    patterns = (config.get("extra_patterns") or {}).get(rule_id) or []
    return [(re.compile(p, _I), PROJECT_PATTERN) for p in patterns]


def compile_headings(config: Dict[str, Any]) -> List[re.Pattern[str]]:
    patterns = [HISTORY_HEADING]
    for pack in language_packs(config):
        patterns += [re.compile(p, _I) for p in pack.history_headings]
    return patterns + [p for p, _ in extra_patterns(config, "EG001")]


def compile_markers(config: Dict[str, Any]) -> List[Tuple[re.Pattern[str], str]]:
    patterns = list(REVISION_MARKERS)
    for pack in language_packs(config):
        patterns += [(re.compile(p, _I), why) for p, why in pack.revision_markers]
    return patterns + extra_patterns(config, "EG002")


def compile_temporal(config: Dict[str, Any]) -> List[Tuple[re.Pattern[str], str]]:
    patterns = [(re.compile(p, _I), why) for p, why in TEMPORAL_PATTERNS]
    for pack in language_packs(config):
        patterns += [(re.compile(p, _I), why) for p, why in pack.temporal]
    patterns += [(re.compile(p, _I), PROJECT_PATTERN) for p in config.get("extra_temporal_patterns") or []]
    return patterns + extra_patterns(config, "EG003")


def lint_text(
    text: str,
    path: str,
    profile: str,
    config: Optional[Dict[str, Any]] = None,
) -> List[Finding]:
    """Lint one Markdown document. ``profile`` is "strict" or "feature"."""
    config = config or DEFAULT_CONFIG
    if IGNORE_FILE in text:
        return []
    severities = dict(PROFILE_SEVERITY[profile])
    for rule_id, value in (config.get("rules") or {}).items():
        # YAML 1.1 reads an unquoted "off" as false.
        level = "off" if value is False or value is None else str(value).lower()
        if rule_id in severities and level in ("off", "warning", "error"):
            severities[rule_id] = level
    headings = compile_headings(config)
    markers = compile_markers(config)
    temporal = compile_temporal(config)
    allow = [re.compile(str(p), _I) for p in (config.get("allow_patterns") or [])]

    findings: List[Finding] = []
    hints = rule_hints(config)

    def report(rule_id: str, line_no: int, column: int, excerpt: str, detail: str = "") -> None:
        severity = severities.get(rule_id, "error")
        if severity == "off":
            return
        rule = RULES[rule_id]
        message = rule.message + (f" ({detail})" if detail else "")
        findings.append(
            Finding(path, line_no, column + 1, rule_id, severity, message, excerpt.strip()[:120], hints[rule_id])
        )

    lines = text.splitlines()
    index = 0
    # YAML front matter
    if lines and lines[0].strip() == "---":
        for end in range(1, len(lines)):
            if lines[end].strip() in ("---", "..."):
                index = end + 1
                break

    fence: Optional[str] = None
    in_comment = False
    comment_buffer: List[Tuple[int, str]] = []
    skip_next = False

    while index < len(lines):
        line_no = index + 1
        raw = lines[index]
        index += 1

        if fence:
            stripped = raw.strip()
            if stripped.startswith(fence[0] * len(fence)) and set(stripped) <= {fence[0]}:
                fence = None
            continue

        if in_comment:
            comment_buffer.append((line_no, raw))
            if "-->" in raw:
                in_comment = False
                body = "\n".join(text for _, text in comment_buffer)
                if IMPACT_REPORT.search(body):
                    report("EG005", comment_buffer[0][0], 0, comment_buffer[0][1], "HTML comment")
                comment_buffer = []
            continue

        if skip_next:
            skip_next = False
            continue
        if IGNORE_NEXT in raw:
            skip_next = True
            continue
        if IGNORE_LINE in raw:
            continue
        if any(p.search(raw) for p in allow):
            continue

        fence_match = FENCE.match(raw)
        if fence_match:
            fence = fence_match.group(1)
            continue

        # Strip HTML comments, tracking multi-line ones. Inline code is blanked
        # first so a comment shown as code is not treated as a comment.
        visible = INLINE_CODE.sub(lambda m: " " * len(m.group(0)), raw)
        while "<!--" in visible:
            start = visible.index("<!--")
            end = visible.find("-->", start + 4)
            if end == -1:
                in_comment = True
                comment_buffer = [(line_no, visible[start:])]
                visible = visible[:start]
                break
            comment = visible[start : end + 3]
            if IMPACT_REPORT.search(comment):
                report("EG005", line_no, start, comment, "HTML comment")
            visible = visible[:start] + " " * len(comment) + visible[end + 3 :]

        masked = _mask(visible)
        # The brackets of a link are syntax, not a tag such as "[new]".
        unlinked = _mask(LINK_TEXT.sub(lambda m: f"\0{m.group(1) or m.group(2) or ''}\0", visible))
        table_row = TABLE_ROW.match(visible)

        heading = HEADING.match(masked)
        if heading:
            title = _clean_heading(heading.group(2) or "")
            if title and any(p.fullmatch(title) for p in headings):
                report("EG001", line_no, 0, raw)
            # Headings are also checked for wording below.

        for pattern, detail in markers:
            if table_row and detail == EMPHASIZED_TAG:
                continue
            match = pattern.search(unlinked)
            if match:
                report("EG002", line_no, match.start(), visible[match.start() : match.end() + 60], detail)
                break

        for match in STRIKETHROUGH.finditer(masked):
            report("EG004", line_no, match.start(), match.group(0))

        for pattern, detail in temporal:
            match = pattern.search(masked)
            if match:
                report("EG003", line_no, match.start(), match.group(0), detail)

    findings.sort(key=lambda f: (f.line, f.column, f.rule))
    return findings


def lint_file(path: Path, root: Path, config: Dict[str, Any], profile: Optional[str] = None) -> List[Finding]:
    relative = relpath(path, root)
    profile = profile or classify(relative, config)
    if profile is None:
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [Finding(relative, 1, 1, "EG000", "error", f"Unreadable file: {exc}", "")]
    return lint_text(text, relative, profile, config)


def collect_targets(root: Path, paths: List[str]) -> List[Path]:
    if not paths:
        return list(iter_markdown_files(root))
    targets: List[Path] = []
    for item in paths:
        candidate = (root / item) if not Path(item).is_absolute() else Path(item)
        if candidate.is_dir():
            targets.extend(iter_markdown_files(candidate))
        elif candidate.is_file():
            targets.append(candidate)
    return targets


def render_findings(findings: List[Finding], with_hints: bool = True) -> str:
    out: List[str] = []
    for finding in findings:
        out.append(finding.format())
    if with_hints and findings:
        out.append("")
        out.append("How to fix:")
        for rule_id, hint in sorted({f.rule: f.hint for f in findings if f.rule in RULES}.items()):
            out.append(f"  {rule_id} {RULES[rule_id].name}: {hint}")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Markdown helpers
# ---------------------------------------------------------------------------


def split_front_matter(text: str) -> Tuple[Dict[str, str], str]:
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            meta: Dict[str, str] = {}
            for raw in lines[1:end]:
                key, sep, value = raw.partition(":")
                if sep and not raw.startswith((" ", "\t", "-")):
                    meta[key.strip()] = value.strip().strip("\"'")
            return meta, "".join(lines[end + 1 :])
    return {}, text


def set_front_matter_value(text: str, key: str, value: str) -> str:
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return f"---\n{key}: {value}\n---\n" + text
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            for i in range(1, end):
                if re.match(rf"^{re.escape(key)}\s*:", lines[i]):
                    lines[i] = f"{key}: {value}\n"
                    return "".join(lines)
            lines.insert(end, f"{key}: {value}\n")
            return "".join(lines)
    return text


def first_heading(text: str) -> str:
    fence = None
    for raw in text.splitlines():
        match = FENCE.match(raw)
        if match:
            fence = None if fence else match.group(1)
            continue
        if fence:
            continue
        heading = HEADING.match(raw)
        if heading and len(heading.group(1)) == 1:
            return (heading.group(2) or "").strip()
    return ""


def extract_section(text: str, title_pattern: re.Pattern[str]) -> Tuple[Optional[str], str]:
    """Remove the first heading section whose title matches ``title_pattern``.

    Returns ``(section_text, remaining_text)``. The section spans from its
    heading to the next heading at the same or a higher level.
    """
    lines = text.splitlines(keepends=True)
    fence = None
    start = None
    level = 0
    for i, raw in enumerate(lines):
        match = FENCE.match(raw)
        if match:
            fence = None if fence else match.group(1)
            continue
        if fence:
            continue
        heading = HEADING.match(raw.rstrip("\n"))
        if not heading:
            continue
        this_level = len(heading.group(1))
        if start is None:
            if title_pattern.match(_clean_heading(heading.group(2) or "")):
                start = i
                level = this_level
        elif this_level <= level:
            section = "".join(lines[start:i])
            head = "".join(lines[:start]).rstrip("\n")
            tail = "".join(lines[i:])
            return section, (head + "\n\n" + tail) if head else tail
    if start is None:
        return None, text
    section = "".join(lines[start:])
    remaining = "".join(lines[:start]).rstrip("\n") + "\n"
    return section, remaining


def slugify(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
    return slug[:60].strip("-") or "decision"


def today() -> str:
    return os.environ.get("EVERGREEN_TODAY") or _dt.date.today().isoformat()


def write_text(path: Path, content: str) -> None:
    """Write UTF-8 text with LF line endings on every platform."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def write_if_changed(path: Path, content: str) -> bool:
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, content)
    return True


def template_path(root: Path, config: Dict[str, Any], name: str) -> Path:
    """The project's own template when it exists, otherwise the extension's."""
    override = root / config["paths"]["templates"] / name
    return override if override.is_file() else TEMPLATES_DIR / name


def load_template(root: Path, config: Dict[str, Any], name: str) -> str:
    return template_path(root, config, name).read_text(encoding="utf-8")


def render(template: str, values: Dict[str, str]) -> str:
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    return template


# ---------------------------------------------------------------------------
# Scaffold
# ---------------------------------------------------------------------------

INDEX_START = "<!-- evergreen:index:start -->"
INDEX_END = "<!-- evergreen:index:end -->"
AGENT_START = "<!-- EVERGREEN START -->"
AGENT_END = "<!-- EVERGREEN END -->"

INTEGRATION_AGENT_FILES = {
    "claude": "CLAUDE.md",
    "copilot": ".github/copilot-instructions.md",
    "gemini": "GEMINI.md",
    "cursor-agent": "AGENTS.md",
    "codex": "AGENTS.md",
}


def agent_files(root: Path, config: Dict[str, Any]) -> List[str]:
    configured = config.get("agent_files", "auto")
    if isinstance(configured, list):
        return [str(p) for p in configured]
    if configured and configured != "auto":
        return [str(configured)]
    integration = None
    for name in ("init-options.json", "integration.json"):
        try:
            data = json.loads((root / ".specify" / name).read_text(encoding="utf-8"))
            integration = data.get("integration") or data.get("ai") or data.get("key")
            if integration:
                break
        except (OSError, ValueError):
            continue
    return [INTEGRATION_AGENT_FILES.get(str(integration), "AGENTS.md")]


def upsert_block(text: str, start: str, end: str, block: str) -> str:
    wrapped = f"{start}\n{block.strip()}\n{end}"
    if start in text and end in text:
        before = text[: text.index(start)]
        after = text[text.index(end) + len(end) :]
        return before + wrapped + after
    if not text.strip():
        return wrapped + "\n"
    return text.rstrip("\n") + "\n\n" + wrapped + "\n"


def scaffold(root: Path, config: Dict[str, Any], quiet: bool = False) -> List[str]:
    paths = config["paths"]
    changed: List[str] = []
    values = {"DATE": today(), **path_values(config)}

    files = {
        Path(paths["living_specs"]) / "README.md": render(
            load_template(root, config, "living-specs-readme.md"), values
        ),
        Path(paths["decisions"]) / "README.md": render(load_template(root, config, "decisions-readme.md"), values),
        Path(paths["history"]) / "README.md": render(load_template(root, config, "history-readme.md"), values),
        Path(paths["changelog"]): render(load_template(root, config, "changelog.md"), values),
    }
    for relative, content in files.items():
        target = root / relative
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            write_text(target, content)
            changed.append(relative.as_posix())

    decisions_dir = root / paths["decisions"]
    if not any(decisions_dir.glob("[0-9][0-9][0-9][0-9]-*.md")):
        created = adr_new(
            root,
            config,
            "Keep documentation evergreen and record history separately",
            "accepted",
            body_template="adr-0000.md",
            number=0,
        )
        changed.append(relpath(created, root))

    block = render(load_template(root, config, "agent-rules.md"), values)
    for name in agent_files(root, config):
        target = root / name
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        updated = upsert_block(current, AGENT_START, AGENT_END, block)
        if write_if_changed(target, updated):
            changed.append(name)

    changed.extend(rebuild_indexes(root, config))
    if not quiet:
        for item in changed:
            print(f"scaffold: wrote {item}")
    return changed


# ---------------------------------------------------------------------------
# ADRs, indexes, changelog
# ---------------------------------------------------------------------------

ADR_FILE = re.compile(r"^(\d{4})-.+\.md$")
ADR_FIELDS = {"status": "status", "estado": "status", "date": "date", "fecha": "date"}
ADR_FIELD_LINE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?(status|estado|date|fecha)(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(\S.*?)\s*$", _I
)


def split_status(raw: str, config: Dict[str, Any]) -> Tuple[str, str]:
    """Split an authored status into the canonical value and its qualifier.

    "propuesta (en M4)" gives ("proposed", "en M4"). The number of the superseding
    ADR stays in the value. An unrecognized status is returned as written.
    """
    value = raw.strip()
    words = {status: status for status in ADR_STATUSES}
    for pack in language_packs(config):
        words.update(pack.statuses)
    words.update(config.get("status_aliases") or {})
    for word in sorted(words, key=len, reverse=True):
        if re.match(rf"{re.escape(word)}(?!\w)", value, _I):
            break
    else:
        return value, ""
    status, rest = words[word], value[len(word) :].strip("*_` ")
    if status == "superseded":
        link = re.match(r"(?:by|por)\s+(?:(?:el|la|the)\s+)?\[?ADR[-\s]*(\d+)\b[^\s\](]*\]?(?:\([^)]*\))?", rest, _I)
        if link:
            status, rest = f"superseded by ADR-{int(link.group(1)):04d}", rest[link.end() :]
    rest = rest.strip().lstrip(",;:.·–—-").strip()
    if re.fullmatch(r"\([^()]*\)", rest):
        rest = rest[1:-1].strip()
    return status, rest


def canonical_status(raw: str, config: Dict[str, Any]) -> str:
    """Map an authored status to the canonical English one, or "unknown".

    The remainder of an English status is kept ("superseded by ADR-0002").
    """
    value = raw.strip()
    for status in ADR_STATUSES:
        if re.match(rf"{status}\b", value, _I):
            return status + value[len(status) :]
    aliases: Dict[str, str] = {}
    for pack in language_packs(config):
        aliases.update(pack.statuses)
    aliases.update(config.get("status_aliases") or {})
    for alias in sorted(aliases, key=len, reverse=True):
        if re.match(rf"{re.escape(alias)}(?!\w)", value, _I):
            return aliases[alias]
    return "unknown"


def adr_body_fields(body: str) -> Tuple[Dict[str, str], str]:
    """Read status and date from the body of an ADR without front matter.

    Two layouts are recognized: ``- Status: accepted`` lines above the first
    second-level heading, and a ``## Status`` section holding one line.
    Returns the fields and the body without them.
    """
    lines = body.splitlines(keepends=True)
    fields: Dict[str, str] = {}
    drop: set[int] = set()
    first_section = len(lines)
    for i, raw in enumerate(lines):
        heading = HEADING.match(raw.rstrip("\n"))
        if heading and len(heading.group(1)) > 1:
            first_section = i
            break
        match = ADR_FIELD_LINE.match(raw)
        if match:
            key = ADR_FIELDS[match.group(1).lower()]
            if key not in fields:
                fields[key] = re.sub(r"[*_`]+$", "", match.group(2)).strip()
                drop.add(i)
    fence = False
    for i in range(first_section, len(lines)):
        if FENCE.match(lines[i]):
            fence = not fence
        heading = None if fence else HEADING.match(lines[i].rstrip("\n"))
        key = ADR_FIELDS.get(_clean_heading(heading.group(2) or "").lower()) if heading else None
        if key is None or key in fields:
            continue
        end = next((j for j in range(i + 1, len(lines)) if HEADING.match(lines[j].rstrip("\n"))), len(lines))
        content = [line.strip() for line in lines[i + 1 : end] if line.strip()]
        if content:
            fields[key] = re.sub(r"^(?:[-*+]\s+)?[*_`]*|[*_`]*$", "", content[0])
            if len(content) == 1:
                drop.update(range(i, end))
    if not drop:
        return fields, body
    kept = "".join(line for i, line in enumerate(lines) if i not in drop)
    return fields, re.sub(r"\n{3,}", "\n\n", kept)


def strip_adr_number(title: str, number: str) -> str:
    """Remove the record's own number from its title: "0003 · X", "3. X", "ADR-0003: X"."""
    prefix = rf"^(?:ADR-\d{{4}}:\s*|(?:ADR[-\s]*)?0*{int(number)}\s*[·:.)|–—-]\s+|(?:ADR[-\s]*)?{number}\s+)"
    return re.sub(prefix, "", title, count=1, flags=_I) or title


def list_adrs(root: Path, config: Dict[str, Any]) -> List[Dict[str, str]]:
    directory = root / config["paths"]["decisions"]
    records: List[Dict[str, str]] = []
    if not directory.is_dir():
        return records
    for path in sorted(directory.iterdir()):
        match = ADR_FILE.match(path.name)
        if not match:
            continue
        text = path.read_text(encoding="utf-8")
        meta, body = split_front_matter(text)
        title = first_heading(body)
        title = strip_adr_number(title, match.group(1))
        fields = adr_body_fields(body)[0]
        authored = meta.get("status") or fields.get("status", "")
        records.append(
            {
                "number": match.group(1),
                "id": f"ADR-{match.group(1)}",
                "title": title,
                "status": canonical_status(authored, config),
                "status_label": authored or "unknown",
                "date": meta.get("date") or fields.get("date", ""),
                "file": path.name,
                "path": relpath(path, root),
            }
        )
    return records


def unknown_status_adrs(adrs: List[Dict[str, str]]) -> List[Dict[str, str]]:
    return [a for a in adrs if a["status"] == "unknown"]


def adr_status_findings(root: Path, config: Dict[str, Any], paths: Iterable[Path]) -> List[Finding]:
    """EG006 for the ADRs among ``paths`` whose status is not recognized."""
    value = (config.get("rules") or {}).get("EG006", "warning")
    severity = "off" if value is False or value is None else str(value).lower()
    if severity not in ("warning", "error"):
        return []
    wanted = {relpath(path, root) for path in paths}
    hint = rule_hints(config)["EG006"]
    return [
        Finding(a["path"], 1, 1, "EG006", severity, RULES["EG006"].message, f"status: {a['status_label']}", hint)
        for a in unknown_status_adrs(list_adrs(root, config))
        if a["path"] in wanted and IGNORE_FILE not in (root / a["path"]).read_text(encoding="utf-8")
    ]


def insert_after_title(body: str, paragraph: str) -> str:
    """Add a paragraph below the first-level heading, or at the top without one."""
    lines = body.splitlines(keepends=True)
    fence = False
    for i, raw in enumerate(lines):
        if FENCE.match(raw):
            fence = not fence
        heading = None if fence else HEADING.match(raw.rstrip("\n"))
        if heading and len(heading.group(1)) == 1:
            head = "".join(lines[: i + 1]).rstrip("\n")
            tail = "".join(lines[i + 1 :]).lstrip("\n")
            return f"{head}\n\n{paragraph}\n" + (f"\n{tail}" if tail else "")
    return f"{paragraph}\n\n" + body.lstrip("\n")


def migrate_adr_text(text: str, config: Dict[str, Any]) -> str:
    """Move status and date from the body of an ADR to its front matter.

    The status becomes the canonical word, also when the front matter already holds
    it; its qualifier becomes a paragraph below the title.
    """
    text = _move_adr_fields(text)
    body = split_front_matter(text)[1]
    field = re.search(r"^status[ \t]*:[ \t]*(.*?)[ \t]*$", text[: len(text) - len(body)], re.MULTILINE)
    authored = field.group(1) if field else ""
    if authored[:1] in ("'", '"'):
        authored = str(_parse_scalar(authored))
    elif " #" in authored:  # a YAML comment
        return text
    status, qualifier = split_status(authored, config)
    if status == authored:
        return text
    if qualifier:
        head = text[: len(text) - len(body)]
        gap = body[: len(body) - len(body.lstrip("\n"))]
        text = head + gap + insert_after_title(body.lstrip("\n"), qualifier[0].upper() + qualifier[1:])
    return set_front_matter_value(text, "status", status)


def _move_adr_fields(text: str) -> str:
    meta, body = split_front_matter(text)
    fields, remaining = adr_body_fields(body)
    missing = {key: value for key, value in fields.items() if not meta.get(key)}
    if not missing or (meta and any(meta.get(key) for key in fields)):
        # Nothing to move, or front matter and body both carry metadata and
        # only the author knows which one is right.
        return text
    head = text[: len(text) - len(body)]
    result = head + remaining if head else "---\n---\n\n" + remaining.lstrip("\n")
    for key in ("status", "date"):
        if key in missing:
            value = missing[key]
            if re.search(r":\s|\s#|^[\[{&*!|>'\"%@`]", value):
                value = json.dumps(value, ensure_ascii=False)
            result = set_front_matter_value(result, key, value)
    return result


def adr_migrate(root: Path, config: Dict[str, Any], dry_run: bool = False) -> List[str]:
    changed: List[str] = []
    for record in list_adrs(root, config):
        path = root / record["path"]
        text = path.read_text(encoding="utf-8")
        migrated = migrate_adr_text(text, config)
        if migrated != text:
            changed.append(record["path"])
            if not dry_run:
                write_text(path, migrated)
    if changed and not dry_run:
        rebuild_indexes(root, config)
    return changed


def adr_new(
    root: Path,
    config: Dict[str, Any],
    title: str,
    status: str = "proposed",
    supersedes: Optional[str] = None,
    body_template: str = "adr-template.md",
    number: Optional[int] = None,
) -> Path:
    directory = root / config["paths"]["decisions"]
    directory.mkdir(parents=True, exist_ok=True)
    existing = [int(r["number"]) for r in list_adrs(root, config)]
    if number is None:
        number = (max(existing) + 1) if existing else 1
    number_str = f"{number:04d}"
    target = directory / f"{number_str}-{slugify(title)}.md"
    content = render(
        load_template(root, config, body_template),
        {**path_values(config), "NUMBER": number_str, "TITLE": title, "STATUS": status, "DATE": today()},
    )
    if supersedes:
        old = find_adr(root, config, supersedes)
        if old is None:
            raise SystemExit(f"adr: no ADR matches {supersedes!r}")
        link = f"Supersedes [ADR-{old['number']}]({old['file']})."
        section = "## More Information\n"
        if section in content:
            content = content.replace(section, f"{section}\n{link}\n", 1)
        else:  # a project template with translated headings
            content = content.rstrip("\n") + f"\n\n{link}\n"
        old_path = root / old["path"]
        old_text = migrate_adr_text(old_path.read_text(encoding="utf-8"), config)
        write_text(old_path, set_front_matter_value(old_text, "status", f"superseded by ADR-{number_str}"))
    write_text(target, content)
    rebuild_indexes(root, config)
    return target


def find_adr(root: Path, config: Dict[str, Any], ref: str) -> Optional[Dict[str, str]]:
    digits = re.sub(r"\D", "", ref)
    if not digits:
        return None
    for record in list_adrs(root, config):
        if int(record["number"]) == int(digits):
            return record
    return None


def adr_set_status(root: Path, config: Dict[str, Any], ref: str, status: str) -> Path:
    record = find_adr(root, config, ref)
    if record is None:
        raise SystemExit(f"adr: no ADR matches {ref!r}")
    path = root / record["path"]
    text = migrate_adr_text(path.read_text(encoding="utf-8"), config)
    write_text(path, set_front_matter_value(text, "status", status))
    rebuild_indexes(root, config)
    return path


def list_living_specs(root: Path, config: Dict[str, Any]) -> List[Dict[str, str]]:
    directory = root / config["paths"]["living_specs"]
    specs: List[Dict[str, str]] = []
    if not directory.is_dir():
        return specs
    for path in sorted(directory.rglob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        meta, body = split_front_matter(path.read_text(encoding="utf-8"))
        specs.append(
            {
                "capability": meta.get("capability") or path.stem,
                "title": first_heading(body) or path.stem,
                "summary": meta.get("summary", ""),
                "path": relpath(path, root),
                "link": path.relative_to(directory).as_posix(),
            }
        )
    return specs


def _replace_index(path: Path, table: str) -> bool:
    if not path.exists():
        return False
    text = path.read_text(encoding="utf-8")
    if INDEX_START not in text or INDEX_END not in text:
        return False
    return write_if_changed(path, upsert_block(text, INDEX_START, INDEX_END, table))


def rebuild_indexes(root: Path, config: Dict[str, Any]) -> List[str]:
    changed: List[str] = []
    specs = list_living_specs(root, config)
    if specs:
        rows = [load_template(root, config, "living-specs-index.md").strip()]
        rows += [f"| [{s['title']}]({s['link']}) | {s['summary']} |" for s in specs]
        table = "\n".join(rows)
    else:
        table = load_template(root, config, "living-specs-index-empty.md").strip()
    spec_index = root / config["paths"]["living_specs"] / "README.md"
    if _replace_index(spec_index, table):
        changed.append(relpath(spec_index, root))

    adrs = list_adrs(root, config)
    if adrs:
        rows = [load_template(root, config, "decisions-index.md").strip()]
        rows += [f"| [{a['id']}]({a['file']}) | {a['title']} | {a['status_label']} | {a['date']} |" for a in adrs]
        table = "\n".join(rows)
    else:
        table = load_template(root, config, "decisions-index-empty.md").strip()
    adr_index = root / config["paths"]["decisions"] / "README.md"
    if _replace_index(adr_index, table):
        changed.append(relpath(adr_index, root))
    return changed


CHANGE_TYPES = ["Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"]


def changelog_add(root: Path, config: Dict[str, Any], change_type: str, entry: str) -> bool:
    change_type = change_type.capitalize()
    if change_type not in CHANGE_TYPES:
        raise SystemExit(f"changelog: type must be one of {', '.join(CHANGE_TYPES)}")
    path = root / config["paths"]["changelog"]
    if not path.exists():
        write_text(path, render(load_template(root, config, "changelog.md"), {"DATE": today(), **path_values(config)}))
    text = path.read_text(encoding="utf-8")
    bullet = f"- {entry.strip()}"
    lines = text.splitlines()

    unreleased = next((i for i, line in enumerate(lines) if re.match(r"^##\s+\[?unreleased\]?", line, _I)), None)
    if unreleased is None:
        first_release = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
        lines[first_release:first_release] = ["## [Unreleased]", ""]
        unreleased = first_release
    section_end = next((i for i in range(unreleased + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    section = lines[unreleased + 1 : section_end]
    if bullet in section:
        return False

    # Locate or create the "### <type>" subsection in canonical order.
    heading = f"### {change_type}"
    if heading in section:
        start = unreleased + 1 + section.index(heading)
        insert_at = start + 1
        while insert_at < section_end and not lines[insert_at].startswith("#"):
            insert_at += 1
        while insert_at - 1 > start and not lines[insert_at - 1].strip():
            insert_at -= 1
        lines.insert(insert_at, bullet)
    else:
        order = CHANGE_TYPES.index(change_type)
        insert_at = section_end
        for i in range(unreleased + 1, section_end):
            match = re.match(r"^###\s+(\w+)", lines[i])
            if match and match.group(1) in CHANGE_TYPES and CHANGE_TYPES.index(match.group(1)) > order:
                insert_at = i
                break
        while insert_at - 1 > unreleased and not lines[insert_at - 1].strip():
            insert_at -= 1
        block = ["", heading, "", bullet]
        if insert_at < len(lines) and lines[insert_at].strip():
            block.append("")
        lines[insert_at:insert_at] = block
    write_text(path, "\n".join(lines).rstrip("\n") + "\n")
    return True


# ---------------------------------------------------------------------------
# Normalize
# ---------------------------------------------------------------------------

CLARIFICATIONS_HEADING = re.compile(r"^clarifications?(?:\s+log)?$", _I)
CONSTITUTION_DATES = (
    r"(?:last\s+amended|última\s+(?:enmienda|modificación|actualización))",
    r"(?:ratified|ratificad[ao])",
)


def clarifications_heading(config: Dict[str, Any]) -> re.Pattern[str]:
    names = [r"clarifications?(?:\s+log)?"] + [pack.clarifications for pack in language_packs(config)]
    return re.compile(rf"^(?:{'|'.join(names)})$", _I)


def constitution_date(text: str) -> str:
    """Last Amended date of the constitution, else Ratified, else today."""
    for label in CONSTITUTION_DATES:
        match = re.search(rf"\b{label}[*_]*\s*:[*_\s]*(\d{{4}}-\d{{2}}-\d{{2}})", text, _I)
        if match:
            return match.group(1)
    return today()


SYNC_REPORT_COMMENT = re.compile(r"<!--(?:(?!-->).)*?sync\s+impact\s+report.*?-->\s*", _I | re.DOTALL)


def resolve_feature_dir(root: Path, config: Dict[str, Any], explicit: Optional[str]) -> Optional[Path]:
    features = root / config["paths"]["features"]
    if explicit:
        candidate = Path(explicit)
        candidate = candidate if candidate.is_absolute() else root / candidate
        if not candidate.is_dir() and (features / explicit).is_dir():
            candidate = features / explicit
        return candidate if candidate.is_dir() else None
    env = os.environ.get("SPECIFY_FEATURE")
    if env and (features / env).is_dir():
        return features / env
    try:
        data = json.loads((root / ".specify" / "feature.json").read_text(encoding="utf-8"))
        value = data.get("feature_directory")
        if value:
            candidate = Path(value)
            candidate = candidate if candidate.is_absolute() else root / candidate
            if candidate.is_dir():
                return candidate
    except (OSError, ValueError):
        pass
    return None


def move_clarifications(root: Path, config: Dict[str, Any], feature_dir: Path) -> Optional[str]:
    spec = feature_dir / "spec.md"
    if not spec.is_file():
        return None
    section, remaining = extract_section(spec.read_text(encoding="utf-8"), clarifications_heading(config))
    if section is None:
        return None
    body_lines = section.splitlines()[1:]
    log = feature_dir / "clarifications.md"
    if log.exists():
        existing = log.read_text(encoding="utf-8")
    else:
        values = {**path_values(config), "FEATURE": feature_dir.name}
        existing = render(load_template(root, config, "clarifications-log.md"), values)
    additions: List[str] = []
    current_heading: Optional[str] = None
    for raw in body_lines:
        heading = HEADING.match(raw)
        if heading:
            current_heading = "## " + (heading.group(2) or "").strip()
            continue
        if not raw.strip():
            continue
        if raw.strip() in existing:
            continue
        if current_heading and current_heading not in existing and current_heading not in additions:
            additions += ["", current_heading, ""]
        elif current_heading is None and "## Undated session" not in existing and "## Undated session" not in additions:
            additions += ["", "## Undated session", ""]
        additions.append(raw.rstrip())
    if additions:
        existing = existing.rstrip("\n") + "\n" + "\n".join(additions) + "\n"
    write_text(log, existing)
    write_text(spec, remaining)
    return log.name


def move_constitution_report(root: Path, config: Dict[str, Any]) -> Optional[str]:
    constitution = root / config["paths"]["constitution"]
    if not constitution.is_file():
        return None
    text = constitution.read_text(encoding="utf-8")
    match = SYNC_REPORT_COMMENT.search(text)
    if not match:
        return None
    report_body = match.group(0).strip()
    report_body = re.sub(r"^<!--\s*", "", report_body)
    report_body = re.sub(r"\s*-->$", "", report_body)
    version = re.search(r"version\s+change\s*:\s*(.+)", report_body, _I)
    remaining = (text[: match.start()] + text[match.end() :]).lstrip("\n")
    title = f"## {constitution_date(remaining)}" + (f": {version.group(1).strip()}" if version else "")
    log = root / config["paths"]["history"] / "constitution-amendments.md"
    if log.exists():
        existing = log.read_text(encoding="utf-8")
    else:
        existing = render(load_template(root, config, "constitution-amendments.md"), path_values(config))
    entry = f"{title}\n\n```text\n{report_body.strip()}\n```\n"
    if report_body.strip() not in existing:
        existing = existing.rstrip("\n") + "\n\n" + entry
        log.parent.mkdir(parents=True, exist_ok=True)
        write_text(log, existing)
    write_text(constitution, remaining)
    return relpath(log, root)


def normalize(root: Path, config: Dict[str, Any], feature: Optional[str], targets: List[str]) -> int:
    scaffold(root, config, quiet=True)
    actions: List[str] = []
    feature_dir = resolve_feature_dir(root, config, feature)
    if "spec" in targets and feature_dir is not None:
        moved = move_clarifications(root, config, feature_dir)
        if moved:
            actions.append(
                f"moved the Clarifications section of {relpath(feature_dir / 'spec.md', root)} to {relpath(feature_dir / 'clarifications.md', root)}"
            )
    if "constitution" in targets:
        moved = move_constitution_report(root, config)
        if moved:
            actions.append(f"moved the Sync Impact Report out of {config['paths']['constitution']} to {moved}")

    lint_paths: List[Path] = []
    if feature_dir is not None:
        lint_paths.extend(iter_markdown_files(feature_dir))
    constitution = root / config["paths"]["constitution"]
    if constitution.is_file():
        lint_paths.append(constitution)
    living = root / config["paths"]["living_specs"]
    if living.is_dir():
        lint_paths.extend(iter_markdown_files(living))

    findings: List[Finding] = []
    for path in lint_paths:
        findings.extend(lint_file(path, root, config))

    print("# sdd-evergreen normalize")
    print()
    print(f"Feature directory: {relpath(feature_dir, root) if feature_dir else 'not resolved'}")
    print(f"Decisions: {config['paths']['decisions']}/  Changelog: {config['paths']['changelog']}")
    if actions:
        print("Actions:")
        for action in actions:
            print(f"- {action}")
    else:
        print("Actions: none needed")
    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity == "warning"]
    print(f"Findings: {len(errors)} error(s), {len(warnings)} warning(s)")
    if findings:
        print()
        print(render_findings(findings))
    return 0


# ---------------------------------------------------------------------------
# Feature status (used by the decide and archive commands)
# ---------------------------------------------------------------------------

FEATURE_FILES = ("spec.md", "plan.md", "tasks.md", "research.md", "data-model.md", "quickstart.md", "clarifications.md")
ARCHIVE_MARKER = ".evergreen.json"
TASK_LINE = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+")


def feature_status(root: Path, config: Dict[str, Any], explicit: Optional[str]) -> Dict[str, Any]:
    feature_dir = resolve_feature_dir(root, config, explicit)
    status: Dict[str, Any] = {"feature_dir": None, "files": {}, "tasks": None, "archived": None}
    if feature_dir is not None:
        status["feature_dir"] = relpath(feature_dir, root)
        status["files"] = {
            name: relpath(feature_dir / name, root) for name in FEATURE_FILES if (feature_dir / name).is_file()
        }
        contracts = feature_dir / "contracts"
        if contracts.is_dir():
            status["files"]["contracts/"] = relpath(contracts, root)
        tasks = feature_dir / "tasks.md"
        if tasks.is_file():
            marks = [m.group(1) for m in map(TASK_LINE.match, tasks.read_text(encoding="utf-8").splitlines()) if m]
            status["tasks"] = {"total": len(marks), "done": sum(1 for m in marks if m.lower() == "x")}
        marker = feature_dir / ARCHIVE_MARKER
        if marker.is_file():
            try:
                status["archived"] = json.loads(marker.read_text(encoding="utf-8"))
            except ValueError:
                status["archived"] = {"archived": True}
    status["living_specs"] = list_living_specs(root, config)
    status["decisions"] = list_adrs(root, config)
    status["paths"] = config["paths"]
    status["templates"] = {"living_spec": relpath(template_path(root, config, "living-spec-template.md"), root)}
    return status


def mark_archived(root: Path, config: Dict[str, Any], explicit: Optional[str], capabilities: List[str]) -> Path:
    feature_dir = resolve_feature_dir(root, config, explicit)
    if feature_dir is None:
        raise SystemExit("mark-archived: feature directory not resolved; pass --feature-dir")
    marker = feature_dir / ARCHIVE_MARKER
    write_text(marker, json.dumps({"archived": today(), "capabilities": capabilities}, indent=2) + "\n")
    return marker


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------


def warn_unknown_statuses(adrs: List[Dict[str, str]]) -> None:
    for adr in unknown_status_adrs(adrs):
        print(f"sdd-evergreen: {adr['path']}: unrecognized ADR status {adr['status_label']!r}", file=sys.stderr)


def context(root: Path, config: Dict[str, Any], as_json: bool) -> int:
    scaffold(root, config, quiet=True)
    specs = list_living_specs(root, config)
    adrs = list_adrs(root, config)
    in_force = [a for a in adrs if a["status"].lower().startswith(("accepted", "proposed"))]
    if as_json:
        print(json.dumps({"paths": config["paths"], "living_specs": specs, "decisions": adrs}, indent=2))
        warn_unknown_statuses(adrs)
        return 0
    paths = config["paths"]
    print("# Evergreen context")
    print()
    print(f"Living specs (current truth): `{paths['living_specs']}/`")
    if specs:
        for spec in specs:
            summary = f": {spec['summary']}" if spec["summary"] else ""
            print(f"- `{spec['path']}` ({spec['capability']}){summary}")
    else:
        print("- none yet")
    print()
    print(f"Decisions in force: `{paths['decisions']}/`")
    if in_force:
        for adr in in_force:
            print(f"- {adr['id']} [{adr['status']}] {adr['title']} (`{adr['path']}`)")
    else:
        print("- none")
    unknown = unknown_status_adrs(adrs)
    if unknown:
        print()
        print("Decisions with an unrecognized status (read them; they may be in force):")
        for adr in unknown:
            print(f"- {adr['id']} [{adr['status_label']}] {adr['title']} (`{adr['path']}`)")
        print(f"- fix: {rule_hints(config)['EG006']}")
        print()
    superseded = [a for a in adrs if a not in in_force and a not in unknown]
    if superseded:
        print(
            f"- {len(superseded)} superseded, deprecated or rejected ADR(s) omitted; open them only for history questions."
        )
    print()
    print("History lives outside evergreen documents:")
    print(f"- release notes: `{paths['changelog']}`")
    print(f"- clarification logs: `{paths['features']}/<feature>/clarifications.md`")
    print(f"- amendment logs: `{paths['history']}/`")
    return 0


# ---------------------------------------------------------------------------
# Guard (coding-agent PostToolUse hook)
# ---------------------------------------------------------------------------

PATH_KEYS = ("file_path", "filePath", "path", "notebook_path", "target_file")


def _find_paths(payload: Any) -> List[str]:
    found: List[str] = []
    if isinstance(payload, dict):
        for container_key in ("tool_input", "toolInput", "input", "toolArgs", "tool_args", "args", "arguments"):
            container = payload.get(container_key)
            if isinstance(container, str):
                try:
                    container = json.loads(container)
                except ValueError:
                    container = None
            if isinstance(container, dict):
                for key in PATH_KEYS:
                    value = container.get(key)
                    if isinstance(value, str) and value:
                        found.append(value)
        for key in PATH_KEYS:
            value = payload.get(key)
            if isinstance(value, str) and value:
                found.append(value)
    return list(dict.fromkeys(found))


def guard(root: Path, config: Dict[str, Any], stdin_text: str) -> int:
    try:
        payload = json.loads(stdin_text) if stdin_text.strip() else {}
    except ValueError:
        return 0
    cwd = payload.get("cwd") if isinstance(payload, dict) else None
    base = Path(cwd) if isinstance(cwd, str) and cwd else root
    messages: List[str] = []
    for raw_path in _find_paths(payload):
        path = Path(raw_path)
        path = path if path.is_absolute() else base / path
        if not path.is_file():
            continue
        findings = [f for f in lint_file(path, root, config) if f.severity == "error"]
        if findings:
            messages.append(render_findings(findings))
    if not messages:
        return 0
    paths = config["paths"]
    sys.stderr.write(
        "sdd-evergreen blocked: the document you just wrote mixes history into an evergreen document.\n"
        "Rewrite the reported lines in place as current-state statements. History belongs in "
        f"{paths['decisions']} (ADRs), {paths['changelog']}, <feature>/clarifications.md or {paths['history']}.\n\n"
        + "\n\n".join(messages)
        + "\n"
    )
    return 2


# ---------------------------------------------------------------------------
# Skill repair (after `specify preset add` or `specify preset remove`)
# ---------------------------------------------------------------------------

PRESET_ID = "evergreen-writing"
PRESET_SECTION = "## Evergreen Documentation Rules (sdd-evergreen)"
# Integrations that support --no-model-invocation, with their skills folder.
SKILL_DIRS = {
    "claude": ".claude/skills",
    "copilot": ".github/skills",
    "droid": ".factory/skills",
    "vibe": ".vibe/skills",
}
CORE_SKILLS = (
    "analyze",
    "checklist",
    "clarify",
    "constitution",
    "converge",
    "implement",
    "plan",
    "specify",
    "tasks",
)


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise SystemExit(f"repair-skills: cannot read {path}: {exc}") from exc
    return data if isinstance(data, dict) else {}


def disable_model_invocation(text: str) -> str:
    """Set ``disable-model-invocation: true`` in the front matter of a skill."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return text
    flag = "disable-model-invocation: true\n"
    for i in range(1, len(lines)):
        if lines[i].startswith("disable-model-invocation:"):
            return "".join(lines[:i]) + flag + "".join(lines[i + 1 :])
        if lines[i].strip() == "---":
            return "".join(lines[:i]) + flag + "".join(lines[i:])
    return text


def strip_preset_section(text: str) -> str:
    start = text.find(PRESET_SECTION)
    if start == -1:
        return text
    following = re.search(r"^## ", text[start + len(PRESET_SECTION) :], re.MULTILINE)
    tail = text[start + len(PRESET_SECTION) + following.start() :] if following else ""
    head = text[:start].rstrip("\n") + "\n"
    return head + "\n" + tail if tail else head


def repair_skills(root: Path) -> List[str]:
    """Restore what a Spec Kit preset change resets in the core skills.

    Spec Kit re-renders the core skills on ``preset add`` and ``preset remove``
    without the options given to ``specify init``, so a project initialized
    with ``--no-model-invocation`` ends with ``disable-model-invocation: false``.
    This applies the recorded option again, and drops the evergreen rules from
    skills that still carry them when the preset is not installed.
    """
    state = _load_json(root / ".specify" / "integration.json")
    settings = state.get("integration_settings")
    settings = settings if isinstance(settings, dict) else {}
    presets = _load_json(root / ".specify" / "presets" / ".registry").get("presets")
    preset_installed = isinstance(presets, dict) and PRESET_ID in presets
    changed: List[str] = []
    for integration, folder in SKILL_DIRS.items():
        entry = settings.get(integration)
        options = entry.get("parsed_options") if isinstance(entry, dict) else None
        no_invocation = isinstance(options, dict) and options.get("no_model_invocation") is True
        for name in CORE_SKILLS:
            path = root / folder / f"speckit-{name}" / "SKILL.md"
            if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
                continue
            text = updated = path.read_text(encoding="utf-8")
            if not preset_installed:
                updated = strip_preset_section(updated)
            if no_invocation:
                updated = disable_model_invocation(updated)
            if updated != text:
                write_text(path, updated)
                changed.append(relpath(path, root))
    return changed


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evergreen", description=__doc__.splitlines()[0])
    parser.add_argument("--root", help="Project root (default: nearest directory containing .specify/)")
    parser.add_argument("--version", action="version", version=f"sdd-evergreen {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("scaffold", help="Create the evergreen layout (idempotent)")

    lint = sub.add_parser("lint", help="Lint documents against the evergreen rules")
    lint.add_argument("paths", nargs="*", help="Files or directories (default: whole project)")
    lint.add_argument("--profile", choices=["auto", "strict", "feature"], default="auto")
    lint.add_argument("--format", choices=["text", "json"], default="text")
    lint.add_argument("--warnings-as-errors", action="store_true")

    sub.add_parser("guard", help="Coding-agent hook: lint the file named in the JSON on stdin")

    norm = sub.add_parser("normalize", help="Move generated history out of evergreen documents, then lint")
    norm.add_argument("--feature-dir", help="Feature directory (default: Spec Kit's active feature)")
    norm.add_argument(
        "--only",
        choices=["spec", "constitution", "all"],
        default="all",
        help="Which documents to normalize",
    )

    ctx = sub.add_parser("context", help="Print living specs and decisions in force")
    ctx.add_argument("--json", action="store_true")

    adr = sub.add_parser("adr", help="Manage architecture decision records")
    adr_sub = adr.add_subparsers(dest="adr_command", required=True)
    new = adr_sub.add_parser("new", help="Create a new ADR from the template")
    new.add_argument("title")
    new.add_argument("--status", default="proposed", help="proposed, accepted, or an alias of either")
    new.add_argument("--supersedes", help="ADR number this decision supersedes")
    status = adr_sub.add_parser("status", help="Set the status of an ADR")
    status.add_argument("adr")
    status.add_argument("status", help="proposed, accepted, rejected, deprecated, or an alias of one of them")
    adr_sub.add_parser("list", help="List ADRs as JSON")
    migrate = adr_sub.add_parser("migrate", help="Move status and date from ADR bodies to front matter")
    migrate.add_argument("--dry-run", action="store_true", help="Print the files without changing them")

    cl = sub.add_parser("changelog", help="Add an entry to the Unreleased section")
    cl.add_argument("type", help="Added, Changed, Deprecated, Removed, Fixed or Security")
    cl.add_argument("entry")

    sub.add_parser("index", help="Regenerate the living-spec and decision indexes")

    feat = sub.add_parser("feature", help="Print the active feature's artifacts and status as JSON")
    feat.add_argument("--feature-dir")

    arch = sub.add_parser("mark-archived", help="Record that a feature was folded into the living specs")
    arch.add_argument("--feature-dir")
    arch.add_argument("--capabilities", default="", help="Comma-separated capability slugs")

    sub.add_parser("paths", help="Print the configured project paths as JSON")
    sub.add_parser("repair-skills", help="Restore Spec Kit skill settings that a preset change resets")
    return parser


def check_status(value: str, allowed: Tuple[str, ...], config: Dict[str, Any]) -> str:
    if canonical_status(value, config) not in allowed:
        raise SystemExit(f"adr: status must be one of {', '.join(allowed)} or an alias of one, not {value!r}")
    return value


def _utf8_streams() -> None:
    # Findings quote document text (arrows, accents); a legacy Windows console
    # code page cannot encode every character.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def main(argv: Optional[List[str]] = None) -> int:
    _utf8_streams()
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve() if args.root else find_project_root()
    config = load_config(root)

    if args.command == "scaffold":
        scaffold(root, config)
        return 0

    if args.command == "lint":
        findings: List[Finding] = []
        forced = None if args.profile == "auto" else args.profile
        targets_in_reach = collect_targets(root, args.paths)
        for path in targets_in_reach:
            in_scope = classify(relpath(path, root), config) is not None
            if not in_scope and (forced is None or not args.paths):
                continue
            findings.extend(lint_file(path, root, config, forced))
        findings.extend(adr_status_findings(root, config, targets_in_reach))
        for problem in scope_problems(config):
            print(f"sdd-evergreen: {problem}", file=sys.stderr)
        if args.format == "json":
            print(json.dumps([asdict(f) for f in findings], indent=2))
        elif findings:
            print(render_findings(findings))
        errors = [f for f in findings if f.severity == "error" or args.warnings_as_errors]
        if args.format == "text":
            warnings = len(findings) - len([f for f in findings if f.severity == "error"])
            print(
                f"\nsdd-evergreen: {len([f for f in findings if f.severity == 'error'])} error(s), {warnings} warning(s)",
                file=sys.stderr,
            )
        return 1 if errors else 0

    if args.command == "guard":
        data = sys.stdin.buffer.read().decode("utf-8", "replace") if not sys.stdin.isatty() else ""
        return guard(root, config, data)

    if args.command == "normalize":
        targets = ["spec", "constitution"] if args.only == "all" else [args.only]
        return normalize(root, config, args.feature_dir, targets)

    if args.command == "context":
        return context(root, config, args.json)

    if args.command == "adr":
        scaffold(root, config, quiet=True)
        if args.adr_command == "new":
            status = check_status(args.status, ("proposed", "accepted"), config)
            path = adr_new(root, config, args.title, status, args.supersedes)
            print(relpath(path, root))
        elif args.adr_command == "status":
            status = check_status(args.status, ("proposed", "accepted", "rejected", "deprecated"), config)
            path = adr_set_status(root, config, args.adr, status)
            print(relpath(path, root))
        elif args.adr_command == "migrate":
            for item in adr_migrate(root, config, args.dry_run):
                print(f"adr migrate: {'would change' if args.dry_run else 'wrote'} {item}")
        else:
            print(json.dumps(list_adrs(root, config), indent=2))
        return 0

    if args.command == "changelog":
        changed = changelog_add(root, config, args.type, args.entry)
        print("changelog: added" if changed else "changelog: entry already present")
        return 0

    if args.command == "index":
        for item in rebuild_indexes(root, config):
            print(f"index: wrote {item}")
        warn_unknown_statuses(list_adrs(root, config))
        return 0

    if args.command == "paths":
        print(json.dumps(config["paths"], indent=2))
        return 0

    if args.command == "repair-skills":
        for item in repair_skills(root):
            print(f"repair-skills: wrote {item}")
        return 0

    if args.command == "feature":
        scaffold(root, config, quiet=True)
        print(json.dumps(feature_status(root, config, args.feature_dir), indent=2))
        return 0

    if args.command == "mark-archived":
        capabilities = [c.strip() for c in args.capabilities.split(",") if c.strip()]
        print(relpath(mark_archived(root, config, args.feature_dir, capabilities), root))
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
