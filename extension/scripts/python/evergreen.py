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
"""

from __future__ import annotations

import argparse
import copy
import datetime as _dt
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

__version__ = "0.1.0"

EXTENSION_ID = "evergreen"
SCRIPT_DIR = Path(__file__).resolve().parent
EXTENSION_DIR = SCRIPT_DIR.parent.parent
TEMPLATES_DIR = EXTENSION_DIR / "templates"

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_CONFIG: Dict[str, Any] = {
    "paths": {
        "living_specs": "docs/specs",
        "decisions": "docs/decisions",
        "history": "docs/history",
        "changelog": "CHANGELOG.md",
        "features": "specs",
        "constitution": ".specify/memory/constitution.md",
    },
    # Agent instruction files that receive the evergreen rules block.
    # "auto" picks the file for the active Spec Kit integration.
    "agent_files": "auto",
    "scopes": {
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
    },
    "rules": {
        # Set a rule to "off", "warning" or "error" to override the profile
        # severity, e.g. EG003: "off".
    },
    # Extra regular expressions treated as EG003 (time-anchored language).
    "extra_temporal_patterns": [],
    # Regular expressions; matching lines are never reported.
    "allow_patterns": [],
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
            return bytes(inner, "utf-8").decode("unicode_escape")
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

    for key, default in DEFAULT_CONFIG.items():
        value = config.get(key)
        if key == "agent_files":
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
                if key == "paths" and not isinstance(sub_value, str):
                    warn(f"{key}.{sub_key}")
                    value[sub_key] = expected
                elif key == "scopes" and not (
                    isinstance(sub_value, list) and all(isinstance(v, str) for v in sub_value)
                ):
                    warn(f"{key}.{sub_key}")
                    value[sub_key] = copy.deepcopy(expected) if expected is not None else []
            for sub_key, sub_default in default.items():
                value.setdefault(sub_key, copy.deepcopy(sub_default))
        elif isinstance(default, list) and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            warn(key)
            config[key] = copy.deepcopy(default)
    return config


def load_yaml(text: str) -> Any:
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text)
    except ImportError:
        return parse_simple_yaml(text)


def load_config(root: Path) -> Dict[str, Any]:
    config = copy.deepcopy(DEFAULT_CONFIG)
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
                for name, patterns in scopes.items():
                    if not (isinstance(patterns, list) and all(isinstance(p, str) for p in patterns)):
                        print(f"sdd-evergreen: ignoring invalid config value for 'scopes.{name}'", file=sys.stderr)
                        continue
                    if replace_scopes or name not in config["scopes"]:
                        config["scopes"][name] = list(patterns)
                    else:
                        merged = config["scopes"][name] + [p for p in patterns if p not in config["scopes"][name]]
                        config["scopes"][name] = merged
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
        "Move the history out: decisions to docs/decisions (ADR), release notes to "
        "CHANGELOG.md, clarification Q&A to <feature>/clarifications.md. Keep only "
        "the resulting current-state statements here.",
    ),
    "EG002": Rule(
        "EG002",
        "revision-marker",
        "Revision marker or change log entry",
        "Rewrite the statement as the current state and drop the marker; git and "
        "CHANGELOG.md already record when and how it changed.",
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
        "Run the evergreen normalize command, which moves the report to docs/history/.",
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
            r"(?:^\s*(?:[-*+]\s+)?|\|\s*)(?:\*\*|__)(?:new|updated|changed|deprecated|removed)(?:\*\*|__)"
            r"|(?:\*\*|__)(?:new|updated|changed|deprecated|removed)(?:\*\*|__)\s*[:\-–—]",
            _I,
        ),
        "emphasized change tag",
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
IMPACT_REPORT = re.compile(r"sync\s+impact\s+report|^\s*version\s+change\s*:", _I)
HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s+(.*?))?\s*#*\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
LINK_TARGET = re.compile(r"\]\([^)]*\)")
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


def compile_temporal(config: Dict[str, Any]) -> List[Tuple[re.Pattern[str], str]]:
    patterns = [(re.compile(p, _I), why) for p, why in TEMPORAL_PATTERNS]
    for extra in config.get("extra_temporal_patterns") or []:
        patterns.append((re.compile(str(extra), _I), "project-specific pattern"))
    return patterns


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
    temporal = compile_temporal(config)
    allow = [re.compile(str(p), _I) for p in (config.get("allow_patterns") or [])]

    findings: List[Finding] = []

    def report(rule_id: str, line_no: int, column: int, excerpt: str, detail: str = "") -> None:
        severity = severities.get(rule_id, "error")
        if severity == "off":
            return
        rule = RULES[rule_id]
        message = rule.message + (f" ({detail})" if detail else "")
        findings.append(
            Finding(path, line_no, column + 1, rule_id, severity, message, excerpt.strip()[:120], rule.hint)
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

        heading = HEADING.match(masked)
        if heading:
            title = _clean_heading(heading.group(2) or "")
            if title and HISTORY_HEADING.match(title):
                report("EG001", line_no, 0, raw)
            # Headings are also checked for wording below.

        for pattern, detail in REVISION_MARKERS:
            match = pattern.search(masked)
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
        for rule_id in sorted({f.rule for f in findings if f.rule in RULES}):
            rule = RULES[rule_id]
            out.append(f"  {rule_id} {rule.name}: {rule.hint}")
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
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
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


def load_template(name: str) -> str:
    return (TEMPLATES_DIR / name).read_text(encoding="utf-8")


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
    values = {"DATE": today(), **{k.upper(): v for k, v in paths.items()}}

    files = {
        Path(paths["living_specs"]) / "README.md": render(load_template("living-specs-readme.md"), values),
        Path(paths["decisions"]) / "README.md": render(load_template("decisions-readme.md"), values),
        Path(paths["history"]) / "README.md": render(load_template("history-readme.md"), values),
        Path(paths["changelog"]): render(load_template("changelog.md"), values),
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

    block = render(load_template("agent-rules.md"), values)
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

ADR_FILE = re.compile(r"^(\d{4})-[a-z0-9-]+\.md$")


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
        title = re.sub(r"^ADR-\d{4}:\s*", "", title)
        records.append(
            {
                "number": match.group(1),
                "id": f"ADR-{match.group(1)}",
                "title": title,
                "status": meta.get("status", "unknown"),
                "date": meta.get("date", ""),
                "file": path.name,
                "path": relpath(path, root),
            }
        )
    return records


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
        load_template(body_template),
        {"NUMBER": number_str, "TITLE": title, "STATUS": status, "DATE": today()},
    )
    if supersedes:
        old = find_adr(root, config, supersedes)
        if old is None:
            raise SystemExit(f"adr: no ADR matches {supersedes!r}")
        content = content.replace(
            "## More Information\n",
            f"## More Information\n\nSupersedes [ADR-{old['number']}]({old['file']}).\n",
            1,
        )
        old_path = root / old["path"]
        old_text = old_path.read_text(encoding="utf-8")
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
    write_text(path, set_front_matter_value(path.read_text(encoding="utf-8"), "status", status))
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
        rows = ["| Capability | Summary |", "| --- | --- |"]
        rows += [f"| [{s['title']}]({s['link']}) | {s['summary']} |" for s in specs]
        table = "\n".join(rows)
    else:
        table = "_No living specs yet. The first `/speckit.evergreen.archive` run creates them._"
    spec_index = root / config["paths"]["living_specs"] / "README.md"
    if _replace_index(spec_index, table):
        changed.append(relpath(spec_index, root))

    adrs = list_adrs(root, config)
    if adrs:
        rows = ["| ADR | Decision | Status | Date |", "| --- | --- | --- | --- |"]
        rows += [f"| [{a['id']}]({a['file']}) | {a['title']} | {a['status']} | {a['date']} |" for a in adrs]
        table = "\n".join(rows)
    else:
        table = "_No decisions recorded yet._"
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
        write_text(path, render(load_template("changelog.md"), {"DATE": today()}))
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


def move_clarifications(feature_dir: Path) -> Optional[str]:
    spec = feature_dir / "spec.md"
    if not spec.is_file():
        return None
    section, remaining = extract_section(spec.read_text(encoding="utf-8"), CLARIFICATIONS_HEADING)
    if section is None:
        return None
    body_lines = section.splitlines()[1:]
    log = feature_dir / "clarifications.md"
    if log.exists():
        existing = log.read_text(encoding="utf-8")
    else:
        existing = load_template("clarifications-log.md").replace("{{FEATURE}}", feature_dir.name)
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
    title = f"## {today()}" + (f": {version.group(1).strip()}" if version else "")
    log = root / config["paths"]["history"] / "constitution-amendments.md"
    if log.exists():
        existing = log.read_text(encoding="utf-8")
    else:
        existing = load_template("constitution-amendments.md")
    entry = f"{title}\n\n```text\n{report_body.strip()}\n```\n"
    if report_body.strip() not in existing:
        existing = existing.rstrip("\n") + "\n\n" + entry
        log.parent.mkdir(parents=True, exist_ok=True)
        write_text(log, existing)
    remaining = (text[: match.start()] + text[match.end() :]).lstrip("\n")
    write_text(constitution, remaining)
    return relpath(log, root)


def normalize(root: Path, config: Dict[str, Any], feature: Optional[str], targets: List[str]) -> int:
    scaffold(root, config, quiet=True)
    actions: List[str] = []
    feature_dir = resolve_feature_dir(root, config, feature)
    if "spec" in targets and feature_dir is not None:
        moved = move_clarifications(feature_dir)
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


def context(root: Path, config: Dict[str, Any], as_json: bool) -> int:
    scaffold(root, config, quiet=True)
    specs = list_living_specs(root, config)
    adrs = list_adrs(root, config)
    in_force = [a for a in adrs if a["status"].lower().startswith(("accepted", "proposed"))]
    if as_json:
        print(json.dumps({"paths": config["paths"], "living_specs": specs, "decisions": adrs}, indent=2))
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
    superseded = [a for a in adrs if a not in in_force]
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
    sys.stderr.write(
        "sdd-evergreen blocked: the document you just wrote mixes history into an evergreen document.\n"
        "Rewrite the reported lines in place as current-state statements. History belongs in "
        "docs/decisions (ADRs), CHANGELOG.md, <feature>/clarifications.md or docs/history.\n\n"
        + "\n\n".join(messages)
        + "\n"
    )
    return 2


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
    new.add_argument("--status", default="proposed", choices=["proposed", "accepted"])
    new.add_argument("--supersedes", help="ADR number this decision supersedes")
    status = adr_sub.add_parser("status", help="Set the status of an ADR")
    status.add_argument("adr")
    status.add_argument("status", choices=["proposed", "accepted", "rejected", "deprecated"])
    adr_sub.add_parser("list", help="List ADRs as JSON")

    cl = sub.add_parser("changelog", help="Add an entry to the Unreleased section")
    cl.add_argument("type", help="Added, Changed, Deprecated, Removed, Fixed or Security")
    cl.add_argument("entry")

    sub.add_parser("index", help="Regenerate the living-spec and decision indexes")

    feat = sub.add_parser("feature", help="Print the active feature's artifacts and status as JSON")
    feat.add_argument("--feature-dir")

    arch = sub.add_parser("mark-archived", help="Record that a feature was folded into the living specs")
    arch.add_argument("--feature-dir")
    arch.add_argument("--capabilities", default="", help="Comma-separated capability slugs")
    return parser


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
        for path in collect_targets(root, args.paths):
            in_scope = classify(relpath(path, root), config) is not None
            if not in_scope and (forced is None or not args.paths):
                continue
            findings.extend(lint_file(path, root, config, forced))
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
            path = adr_new(root, config, args.title, args.status, args.supersedes)
            print(relpath(path, root))
        elif args.adr_command == "status":
            path = adr_set_status(root, config, args.adr, args.status)
            print(relpath(path, root))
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
