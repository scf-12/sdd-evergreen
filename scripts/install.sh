#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 scf-12 and the sdd-evergreen contributors
#
# Install, upgrade or remove sdd-evergreen (extension + preset) in a Spec Kit project.
# Run with --help for the options.
set -euo pipefail

REPO="scf-12/sdd-evergreen"
VERSION="0.2.1"

usage() {
    cat <<'USAGE'
Install, upgrade or remove sdd-evergreen in a Spec Kit project.

Usage, from the root of a project initialized with `specify init`:
  curl -fsSL https://raw.githubusercontent.com/scf-12/sdd-evergreen/main/scripts/install.sh | bash -s -- [options]
  bash install.sh [options]

Options:
  --yes, -y          confirm Spec Kit's "Untrusted Source" prompt for the release download;
                     required when no terminal is available (CI, containers, agents)
  --version X.Y.Z    install a published release (default: the pinned one)
  --ref REF          install a git branch, tag or commit; no release needed
  --local PATH       install from a local checkout
  --no-preset        install the extension only
  --no-gitignore     leave .gitignore unchanged
  --uninstall        remove the preset and the extension, and restore the core skills
  -h, --help         show this help

Environment:
  EVERGREEN_RELEASE_BASE_URL   folder URL with the release archives (for mirrors)
USAGE
}

fail() { echo "sdd-evergreen: $*" >&2; exit 1; }

evergreen() { bash .specify/extensions/evergreen/scripts/bash/evergreen.sh "$@" </dev/null; }

# Spec Kit asks for confirmation before it installs an extension from a URL and
# has no option to skip the prompt. Under `curl | bash` standard input is this
# script, so the answer comes from the terminal or from --yes.
add_extension_from_url() {
    if [[ $ASSUME_YES -eq 1 ]]; then
        printf 'y\n' | specify extension add --from "$@"
    elif [[ -t 0 ]]; then
        specify extension add --from "$@"
    else
        specify extension add --from "$@" </dev/tty
    fi
}

# Spec Kit writes a new installed_at timestamp here on every installation.
extension_registry() { cat .specify/extensions/.registry 2>/dev/null || true; }

has_terminal() { [[ -t 0 ]] || { : </dev/tty; } 2>/dev/null; }

update_gitignore() {
    [[ -f .gitignore ]] || git rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 0
    local current="" entry missing=()
    [[ -f .gitignore ]] && current="$(tr -d '\r' <.gitignore)"
    for entry in \
        ".specify/extensions/.cache/" \
        ".specify/extensions/.backup/" \
        ".specify/extensions/evergreen/.specify-dev/" \
        ".specify/extensions/evergreen/local-config.yml"; do
        grep -qxF -- "$entry" <<<"$current" || missing+=("$entry")
    done
    [[ ${#missing[@]} -gt 0 ]] || return 0
    {
        if [[ -n "$current" ]]; then
            [[ -z "$(tail -c 1 .gitignore)" ]] || echo
            echo
        fi
        echo "# sdd-evergreen: machine-local files"
        printf '%s\n' "${missing[@]}"
    } >>.gitignore
    echo "Added ${#missing[@]} entries to .gitignore."
}

uninstall() {
    if [[ $preset_installed -eq 1 ]]; then
        specify preset remove evergreen-writing </dev/null
    fi
    if [[ -d .specify/extensions/evergreen ]]; then
        evergreen repair-skills || echo "sdd-evergreen: could not restore the core skills; see 'Upgrading and removal' in the README." >&2
    fi
    if [[ $extension_installed -eq 1 ]]; then
        specify extension remove evergreen --force </dev/null
    fi
    echo "sdd-evergreen is removed. The documents and the evergreen block of the agent instruction file stay in place."
}

main() {
    local local_path="" ref="" with_preset=1 with_gitignore=1 remove=0
    ASSUME_YES=0

    while [[ $# -gt 0 ]]; do
        case "$1" in
            --version|--local|--ref)
                [[ $# -ge 2 ]] || { echo "install.sh: $1 needs a value" >&2; exit 2; } ;;
        esac
        case "$1" in
            --version) VERSION="${2#v}"; shift 2 ;;
            --local) local_path="$2"; shift 2 ;;
            --ref) ref="$2"; shift 2 ;;
            --no-preset) with_preset=0; shift ;;
            --no-gitignore) with_gitignore=0; shift ;;
            --uninstall) remove=1; shift ;;
            -y|--yes) ASSUME_YES=1; shift ;;
            -h|--help) usage; exit 0 ;;
            *) echo "install.sh: unknown option $1" >&2; exit 2 ;;
        esac
    done

    command -v specify >/dev/null 2>&1 || fail "the Spec Kit CLI (specify) is not on PATH. Install it with: uv tool install specify-cli --from git+https://github.com/github/spec-kit.git"
    [[ -d .specify ]] || fail "no .specify/ directory here. Run 'specify init . --integration claude' first, from the project root."

    local python_ok=0 candidate
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 \
            && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' </dev/null >/dev/null 2>&1; then
            python_ok=1
            break
        fi
    done
    [[ $python_ok -eq 1 ]] || fail "Python 3.9 or newer is required (python3 or python on PATH)."

    local extension_list preset_list
    extension_list="$(specify extension list </dev/null 2>/dev/null || true)"
    preset_list="$(specify preset list </dev/null 2>/dev/null || true)"
    extension_installed=0
    [[ "$extension_list" == *"Evergreen Docs"* ]] && extension_installed=1
    preset_installed=0
    [[ "$preset_list" == *"Evergreen Writing"* ]] && preset_installed=1

    if [[ $remove -eq 1 ]]; then
        uninstall
        return 0
    fi

    local force=()
    [[ $extension_installed -eq 1 ]] && force=(--force)

    if [[ -n "$ref" ]]; then
        command -v git >/dev/null 2>&1 || fail "git is required for --ref."
        checkout="$(mktemp -d)"
        trap 'rm -rf "$checkout"' EXIT
        echo "Fetching ${REPO}@${ref} ..."
        if ! git clone --quiet --depth 1 --branch "$ref" "https://github.com/${REPO}.git" "$checkout" 2>/dev/null; then
            git clone --quiet "https://github.com/${REPO}.git" "$checkout" || fail "could not clone ${REPO}."
            git -C "$checkout" checkout --quiet "$ref" || fail "unknown ref ${ref}."
        fi
        local_path="$checkout"
    fi

    if [[ -n "$local_path" ]]; then
        [[ -f "$local_path/extension/extension.yml" ]] || fail "$local_path is not an sdd-evergreen checkout."
        echo "Installing the evergreen extension from $local_path ..."
        specify extension add --dev "$local_path/extension" ${force[@]+"${force[@]}"} </dev/null
    else
        local registry base="${EVERGREEN_RELEASE_BASE_URL:-https://github.com/${REPO}/releases/download/v${VERSION}}"
        [[ $ASSUME_YES -eq 1 ]] || has_terminal \
            || fail "Spec Kit asks for confirmation before it installs from a URL and no terminal is available. Pass --yes to confirm the download from ${base}."
        echo "Installing the evergreen extension v${VERSION} ..."
        registry="$(extension_registry)"
        add_extension_from_url "${base}/sdd-evergreen-extension-${VERSION}.zip" ${force[@]+"${force[@]}"}
        # Spec Kit exits with status 0 when the answer to the prompt is "no", and an
        # earlier installation leaves the extension folder in place.
        [[ -d .specify/extensions/evergreen && "$(extension_registry)" != "$registry" ]] \
            || fail "the installation was declined; nothing changed."
    fi

    if [[ $with_preset -eq 1 ]]; then
        if [[ $preset_installed -eq 1 ]]; then
            specify preset remove evergreen-writing </dev/null
        fi
        echo "Installing the evergreen-writing preset ..."
        if [[ -n "$local_path" ]]; then
            specify preset add --dev "$local_path/preset" </dev/null
        else
            specify preset add --from "${base}/sdd-evergreen-preset-${VERSION}.zip" </dev/null
        fi
        # Spec Kit drops the --no-model-invocation setting when it composes a preset.
        evergreen repair-skills
    fi

    echo "Creating the evergreen layout ..."
    evergreen scaffold
    [[ $with_gitignore -eq 0 ]] || update_gitignore

    cat <<'EOF_SUMMARY'

sdd-evergreen is installed.
  - Spec Kit hooks: .specify/extensions.yml
  - Coding-agent write guard: registered by Spec Kit (Claude Code: .claude/settings.json)
  - Project folders:
EOF_SUMMARY
    evergreen paths
    echo "Next: run /speckit.constitution, then /speckit.specify as usual."
}

# The function call is the last line, so a truncated download runs nothing.
main "$@"
