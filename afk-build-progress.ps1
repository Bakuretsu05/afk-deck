<#
Progress of the unattended build (afk-build.ps1): one bar for the run, one for the ticket being
built, and two for Claude usage (the 5-hour and weekly limits, from the newest rate_limit_event a
session logged: as of that session's last API call, for the account the run uses). A copy of
DEVT-Data-Hub's old afk-progress.ps1, reading out\afk-build\ instead.

    powershell -NoProfile -ExecutionPolicy Bypass -File afk-build-progress.ps1 [-Once]

Refreshes every 5 seconds until Ctrl+C; -Once prints it a single time. Reads the newest
out\afk-build\<run>\state.json and the running ticket's session stream. Nothing is written.

A ticket's stage is read from what its session does, in this order (never going back):
Reading, Building (its first edit), Reviewing (/code-review), Committing (its first git commit),
then Finished when afk-build.ps1 has checked it.
#>
param([switch]$Once, [int]$Seconds = 5)

$logsRoot = Join-Path $PSScriptRoot 'out\afk-build'

function Read-Shared([string]$path) {
    # The runner and the session keep their files open; read without locking them.
    try {
        $fs = [IO.File]::Open($path, 'Open', 'Read', 'ReadWrite')
        try { (New-Object IO.StreamReader($fs, [Text.Encoding]::UTF8)).ReadToEnd() } finally { $fs.Close() }
    } catch { '' }
}
function Bar([double]$fraction, [int]$width = 30) {
    $fraction = [Math]::Max([double]0, [Math]::Min([double]1, $fraction))
    $full = [int][Math]::Round($fraction * $width)
    '[' + ('#' * $full) + ('.' * ($width - $full)) + ']'
}
function Span([TimeSpan]$t) { '{0:00}:{1:00}' -f [Math]::Floor($t.TotalHours), $t.Minutes }
function Unescape([string]$s) { try { [regex]::Unescape($s) } catch { $s } }

# What a session has done so far, from its stream-json file.
function Session-Progress([string]$stream) {
    $stages = @('Reading', 'Building', 'Reviewing', 'Committing')
    $text = Read-Shared $stream
    $stage = 0; $calls = 0; $last = ''
    foreach ($m in [regex]::Matches($text, '"type":"tool_use","id":"[^"]+","name":"([^"]+)","input":\{')) {
        $calls++
        $tool = $m.Groups[1].Value
        $end = $text.IndexOf("`n", $m.Index + $m.Length)
        if ($end -lt 0) { $end = $text.Length }
        $input = $text.Substring($m.Index + $m.Length, [Math]::Min(4000, $end - $m.Index - $m.Length))
        $cmd  = [regex]::Match($input, '"command":"((?:[^"\\]|\\.)*)"').Groups[1].Value
        $desc = [regex]::Match($input, '"description":"((?:[^"\\]|\\.)*)"').Groups[1].Value
        $at = 0
        if ($tool -in 'Edit', 'Write', 'NotebookEdit') { $at = 1 }
        if (($tool -eq 'Skill' -and $input -match 'code-review') -or ($tool -eq 'Agent' -and $desc -match '(?i)review')) { $at = 2 }
        if ($cmd -match 'git(\.exe)?\s+(-C\s+\S+\s+)?commit') { $at = 3 }
        if ($at -gt $stage) { $stage = $at }
        $file = [regex]::Match($input, '"(?:file_path|pattern|skill)":"((?:[^"\\]|\\.)*)"').Groups[1].Value
        $what = if ($desc) { $desc } elseif ($cmd) { $cmd } elseif ($file) { "$tool " + ((Unescape $file) -split '[\\/]')[-1] } else { $tool }
        $last = (Unescape $what) -replace '\s+', ' '
    }
    $done = [regex]::IsMatch($text, '"type":"result"')
    @{ Stages = $stages; Stage = $stage; Calls = $calls; Last = $last; Done = $done }
}

# Claude usage: the newest rate_limit_event a session logged (the 5-hour and weekly windows of the
# account the run's sessions use, as of that session's last API call).
function Usage([string]$runDir, [string]$preferred) {
    $streams = @()
    if ($preferred) { $streams += Join-Path $runDir $preferred }
    $streams += @(Get-ChildItem -LiteralPath $runDir -Filter '*-session*.jsonl' | Sort-Object LastWriteTime -Descending |
        ForEach-Object { $_.FullName })
    foreach ($path in ($streams | Select-Object -Unique)) {
        $events = [regex]::Matches((Read-Shared $path), '\{"type":"rate_limit_event".*')
        if ($events.Count -eq 0) { continue }
        $e = $events[$events.Count - 1].Value
        $win = @{}
        foreach ($name in 'five_hour', 'seven_day') {
            $m = [regex]::Match($e, '"' + $name + '":\{"utilization":([\d.]+),"resetsAt":(\d+)')
            if ($m.Success) {
                $win[$name] = @{ Used = [double]::Parse($m.Groups[1].Value, [Globalization.CultureInfo]::InvariantCulture)
                                 Resets = [DateTimeOffset]::FromUnixTimeSeconds([long]$m.Groups[2].Value).LocalDateTime }
            }
        }
        $status = [regex]::Match($e, '"status":"([^"]+)"').Groups[1].Value
        return @{ Windows = $win; Status = $status; From = Split-Path -Leaf $path }
    }
    $null
}

# The Claude account logged in on this PC now (~/.claude.json): new sessions start under it.
function Login-Now {
    # A pattern, not ConvertFrom-Json, which refuses the file over keys that differ only in case.
    try { [regex]::Match([IO.File]::ReadAllText((Join-Path $env:USERPROFILE '.claude.json')),
                         '"oauthAccount"\s*:\s*\{[^{}]*?"emailAddress"\s*:\s*"([^"]+)"').Groups[1].Value }
    catch { '' }
}

function Show {
    $run = Get-ChildItem -LiteralPath $logsRoot -Directory -ErrorAction SilentlyContinue |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'state.json') } |
        Sort-Object { (Get-Item -LiteralPath (Join-Path $_.FullName 'state.json')).LastWriteTime } | Select-Object -Last 1
    if (-not $run) { Write-Host 'No run with a state.json in out\afk-build\ yet.'; return }
    $s = (Read-Shared (Join-Path $run.FullName 'state.json')) | ConvertFrom-Json
    if (-not $s) { Write-Host 'state.json is being written; next refresh.'; return }

    $now = Get-Date
    $first = Get-Content -LiteralPath (Join-Path $run.FullName 'run.log') -TotalCount 1 -ErrorAction SilentlyContinue
    if ($first -match '^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})') { $s.started = $Matches[1] }
    $alive = $s.outcome -eq 'running' -and (Get-Process -Id $s.pid -ErrorAction SilentlyContinue)
    $outcome = if ($s.outcome -eq 'running' -and -not $alive) { 'runner gone' } else { $s.outcome }
    $runEnd = if ($s.ended) { [datetime]$s.ended } else { $now }
    $runColor = @{ running = 'Cyan'; finished = 'Green'; stopped = 'Red'; 'runner gone' = 'Red' }[$outcome]

    $total = @($s.tickets).Count
    $closed = @($s.tickets | Where-Object { $_.state -in 'finished', 'held', 'skipped' }).Count
    $cur = $s.tickets | Where-Object { $_.state -in 'running', 'limit' } | Select-Object -First 1
    $curProgress = $null
    $part = 0
    if ($cur -and $cur.stream) {
        $curProgress = Session-Progress (Join-Path $run.FullName $cur.stream)
        $part = ($curProgress.Stage + 0.5) / ($curProgress.Stages.Count + 1)
    }

    Write-Host ("AFK build {0}   started {1:ddd HH:mm}, {2} so far   " -f $run.Name, [datetime]$s.started, (Span ($runEnd - [datetime]$s.started))) -NoNewline
    Write-Host (" {0} " -f $outcome.ToUpper()) -ForegroundColor Black -BackgroundColor $runColor
    if ($s.reason) { Write-Host ("  " + $s.reason) -ForegroundColor Red }
    Write-Host ''
    Write-Host ("Run     {0}  {1} of {2} tickets closed" -f (Bar (($closed + $part) / [Math]::Max(1, $total))), $closed, $total)
    if ($curProgress) {
        $label = if ($cur.state -eq 'limit') { $cur.note } else { $curProgress.Stages[$curProgress.Stage] }
        Write-Host ("Ticket  {0}  {1}: {2} (stage {3} of {4})" -f (Bar $part), $cur.nn, $label, ($curProgress.Stage + 1), ($curProgress.Stages.Count + 1))
        Write-Host ("        {0} tool calls; last: {1}" -f $curProgress.Calls, $(if ($curProgress.Last.Length -gt 90) { $curProgress.Last.Substring(0, 90) + '...' } else { $curProgress.Last })) -ForegroundColor DarkGray
    }
    $usage = Usage $run.FullName $(if ($cur) { $cur.stream } else { '' })
    $loginNow = Login-Now
    $sessionAccount = if ($cur -and $cur.account) { $cur.account } else { '' }
    if ($sessionAccount) {
        Write-Host ("Account {0} (ticket {1}'s session)" -f $sessionAccount, $cur.nn) -NoNewline
        if ($loginNow -and $loginNow -ne $sessionAccount) { Write-Host ("; logged in now: {0}" -f $loginNow) -ForegroundColor Yellow } else { Write-Host '' }
    } elseif ($loginNow) {
        Write-Host ("Account {0} (logged in now)" -f $loginNow)
    }
    # The usage figures are the account's whose session logged them: shown only when that is the
    # account logged in now, named beside the bars.
    $usageTicket = if ($usage -and $usage.From -match '^(\d+)-session') { $s.tickets | Where-Object { $_.nn -eq $Matches[1] } | Select-Object -First 1 }
    $usageAccount = if ($usageTicket -and $usageTicket.account) { $usageTicket.account } else { '' }
    if ($usage -and -not ($usageAccount -and (-not $loginNow -or $usageAccount -eq $loginNow))) {
        $whose = if ($usageAccount) { "are $usageAccount's" } else { 'came from an account the run did not record' }
        Write-Host ("Use     no figures for {0} yet (the run's last figures {1})" -f $loginNow, $whose) -ForegroundColor DarkGray
        $usage = $null
    }
    if ($usage) {
        Write-Host ("        usage of {0}, from ticket {1}'s session" -f $usageAccount, $usageTicket.nn) -ForegroundColor DarkGray
        foreach ($w in @(@('five_hour', 'Use 5h'), @('seven_day', 'Use wk'))) {
            $u = $usage.Windows[$w[0]]
            if (-not $u) { continue }
            $pct = [int][Math]::Round($u.Used * 100)
            $color = if ($pct -ge 90) { 'Red' } elseif ($pct -ge 70) { 'Yellow' } else { 'Gray' }
            Write-Host ("{0,-8}{1}  {2,3}%  resets {3:ddd HH:mm}" -f $w[1], (Bar $u.Used), $pct, $u.Resets) -ForegroundColor $color
        }
        if ($usage.Status -and $usage.Status -ne 'allowed') { Write-Host ("        usage status: {0}" -f $usage.Status) -ForegroundColor Red }
    }
    Write-Host ''

    $badge = @{ waiting = @('waiting', 'DarkGray'); running = @('RUNNING', 'Cyan'); limit = @('LIMIT', 'Yellow');
                finished = @('BUILT', 'Green'); held = @('HELD', 'Yellow'); skipped = @('SKIPPED', 'DarkYellow');
                stopped = @('STOPPED', 'Red') }
    foreach ($t in $s.tickets) {
        $b = $badge[$t.state]; if (-not $b) { $b = @($t.state, 'Gray') }
        $time = ''
        if ($t.started) {
            $end = if ($t.ended) { [datetime]$t.ended } else { $now }
            $time = Span ($end - [datetime]$t.started)
        }
        $title = if ($t.title.Length -gt 52) { $t.title.Substring(0, 52) + '...' } else { $t.title }
        Write-Host ('  {0}  ' -f $t.nn) -NoNewline
        Write-Host ('{0,-8}' -f $b[0]) -ForegroundColor $b[1] -NoNewline
        Write-Host (' {0,5}  {1}' -f $time, $title)
        if ($t.state -in 'held', 'skipped', 'stopped' -and $t.note) { Write-Host ('                       ' + $t.note) -ForegroundColor DarkGray }
    }
    Write-Host ''
    Write-Host ("Logs: {0}" -f $run.FullName) -ForegroundColor DarkGray
}

if ($Once) { Show; return }
while ($true) {
    Clear-Host
    Show
    Write-Host ("Refreshed {0:HH:mm:ss}. Ctrl+C to close; the build carries on." -f (Get-Date)) -ForegroundColor DarkGray
    Start-Sleep -Seconds $Seconds
}
