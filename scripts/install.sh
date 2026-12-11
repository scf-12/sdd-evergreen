#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 scf-12 and the sdd-evergreen contributors
#
# Install or upgrade sdd-evergreen (extension + preset) in a Spec Kit project.
#
# Usage, from the root of a project initialized with `specify init`:
#   curl -fsSL https://raw.githubusercontent.com/scf-12/sdd-evergreen/main/scripts/install.sh | bash
#   bash install.sh --version 0.1.0                    # a published release (default: the pinned one)
#   bash install.sh --ref main                         # a git branch, tag or commit, no release needed
#   bash install.sh --local /path/to/sdd-evergreen     # a local checkout
#   bash install.sh --no-preset                        # extension only
set -euo pipefail

REPO="scf-12/sdd-evergreen"
VERSION="0.1.0"
LOCAL=""
REF=""
WITH_PRESET=1

usage() {
    sed -n '5,13p' "$0" 2>/dev/null | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --version) VERSION="${2#v}"; shift 2 ;;
        --local) LOCAL="$2"; shift 2 ;;
        --ref) REF="$2"; shift 2 ;;
        --no-preset) WITH_PRESET=0; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "install.sh: unknown option $1" >&2; exit 2 ;;
    esac
done

fail() { echo "sdd-evergreen: $*" >&2; exit 1; }

command -v specify >/dev/null 2>&1 || fail "the Spec Kit CLI (specify) is not on PATH. Install it with: uv tool install specify-cli --from git+https://github.com/github/spec-kit.git"
[[ -d .specify ]] || fail "no .specify/ directory here. Run 'specify init . --integration claude' first, from the project root."

python_ok=0
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 \
        && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
        python_ok=1
        break
    fi
done
[[ $python_ok -eq 1 ]] || fail "Python 3.9 or newer is required (python3 or python on PATH)."

extension_list="$(specify extension list 2>/dev/null || true)"
preset_list="$(specify preset list 2>/dev/null || true)"
extension_installed=0
[[ "$extension_list" == *"Evergreen Docs"* ]] && extension_installed=1
preset_installed=0
[[ "$preset_list" == *"Evergreen Writing"* ]] && preset_installed=1

force=()
[[ $extension_installed -eq 1 ]] && force=(--force)

if [[ -n "$REF" ]]; then
    command -v git >/dev/null 2>&1 || fail "git is required for --ref."
    checkout="$(mktemp -d)"
    trap 'rm -rf "$checkout"' EXIT
    echo "Fetching ${REPO}@${REF} ..."
    if ! git clone --quiet --depth 1 --branch "$REF" "https://github.com/${REPO}.git" "$checkout" 2>/dev/null; then
        git clone --quiet "https://github.com/${REPO}.git" "$checkout" || fail "could not clone ${REPO}."
        git -C "$checkout" checkout --quiet "$REF" || fail "unknown ref ${REF}."
    fi
    LOCAL="$checkout"
fi

if [[ -n "$LOCAL" ]]; then
    [[ -f "$LOCAL/extension/extension.yml" ]] || fail "$LOCAL is not an sdd-evergreen checkout."
    echo "Installing the evergreen extension from $LOCAL ..."
    specify extension add --dev "$LOCAL/extension" ${force[@]+"${force[@]}"}
    if [[ $WITH_PRESET -eq 1 ]]; then
        [[ $preset_installed -eq 1 ]] && specify preset remove evergreen-writing
        echo "Installing the evergreen-writing preset from $LOCAL ..."
        specify preset add --dev "$LOCAL/preset"
    fi
else
    base="https://github.com/${REPO}/releases/download/v${VERSION}"
    echo "Installing the evergreen extension v${VERSION} ..."
    specify extension add --from "${base}/sdd-evergreen-extension-${VERSION}.zip" ${force[@]+"${force[@]}"}
    if [[ $WITH_PRESET -eq 1 ]]; then
        [[ $preset_installed -eq 1 ]] && specify preset remove evergreen-writing
        echo "Installing the evergreen-writing preset v${VERSION} ..."
        specify preset add --from "${base}/sdd-evergreen-preset-${VERSION}.zip"
    fi
fi

echo "Creating the evergreen layout ..."
bash .specify/extensions/evergreen/scripts/bash/evergreen.sh scaffold

cat <<'EOF'

sdd-evergreen is installed.
  - Spec Kit hooks: .specify/extensions.yml
  - Coding-agent write guard: registered by Spec Kit (Claude Code: .claude/settings.json)
  - Living specs: docs/specs/   Decisions: docs/decisions/   History: docs/history/, CHANGELOG.md
Next: run /speckit.constitution, then /speckit.specify as usual.
EOF
