# Makes a build lane: a git worktree of this repo where one session builds one ticket while other
# lanes build others (decisions\0020). Lane a, b or c lives in ..\afk-deck-lanes\<lane> on branch
# lane-<lane>, shares this folder's python\ (a junction), and has its own out\ and runs\, with the
# sample workspace's deck on its own port (a 8767, b 8768, c 8769). Run again to remake the sample.
#   powershell -NoProfile -ExecutionPolicy Bypass -File make-lane.ps1 a
param([Parameter(Mandatory)][ValidateSet('a', 'b', 'c')][string]$Lane)
$ErrorActionPreference = 'Stop'

$main = $PSScriptRoot
$port = @{ a = 8767; b = 8768; c = 8769 }[$Lane]
$dir = Join-Path (Split-Path $main -Parent) "afk-deck-lanes\$Lane"

if (-not (Test-Path (Join-Path $main 'python\python.exe'))) { throw 'python\ is missing here: run make-python.ps1 first' }
if (-not (Test-Path $dir)) {
    git -C $main worktree add -b "lane-$Lane" $dir main
    if ($LASTEXITCODE) { throw "git worktree add failed ($LASTEXITCODE)" }
}
$python = Join-Path $dir 'python'
if (-not (Test-Path $python)) { New-Item -ItemType Junction -Path $python -Target (Join-Path $main 'python') | Out-Null }

& (Join-Path $dir 'python\python.exe') -B (Join-Path $dir 'make-sample.py') $port
if ($LASTEXITCODE) { throw "make-sample.py failed ($LASTEXITCODE)" }
"lane $Lane ready: $dir, branch lane-$Lane, sample deck on port $port"
