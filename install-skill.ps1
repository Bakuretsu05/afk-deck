# Installs the /afk-deck skill (skill\afk-deck\SKILL.md in this repo) into the user's skills folder,
# %USERPROFILE%\.claude\skills\afk-deck, with this deck's folder written into it. Run it again after
# the skill changes or the deck moves:
#   powershell -NoProfile -ExecutionPolicy Bypass -File install-skill.ps1
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$source = Join-Path $here 'skill\afk-deck\SKILL.md'
$target = Join-Path $env:USERPROFILE '.claude\skills\afk-deck'
New-Item -ItemType Directory -Force $target | Out-Null
$text = [IO.File]::ReadAllText($source).Replace('{{DECK}}', ($here -replace '\\', '/'))
# UTF-8 without a byte-order mark: a BOM before the front matter hides the skill's name.
[IO.File]::WriteAllText((Join-Path $target 'SKILL.md'), $text, (New-Object Text.UTF8Encoding $false))
Write-Output "Installed /afk-deck to $target (deck at $here)"
