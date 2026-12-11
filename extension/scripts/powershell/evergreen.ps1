# SPDX-License-Identifier: Apache-2.0
# Thin launcher for the sdd-evergreen CLI. Requires Python 3.9+.
$ErrorActionPreference = 'Stop'
$cli = Join-Path $PSScriptRoot '..\python\evergreen.py'

foreach ($candidate in @('python3', 'python', 'py')) {
    $command = Get-Command $candidate -ErrorAction SilentlyContinue
    if (-not $command) { continue }
    & $command.Source -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>$null
    if ($LASTEXITCODE -ne 0) { continue }
    if ($input) {
        $input | & $command.Source $cli @args
    } else {
        & $command.Source $cli @args
    }
    exit $LASTEXITCODE
}

[Console]::Error.WriteLine('sdd-evergreen: Python 3.9 or newer is required on PATH (python3, python or py).')
if ($args.Count -gt 0 -and $args[0] -eq 'guard') { exit 0 }
exit 1
