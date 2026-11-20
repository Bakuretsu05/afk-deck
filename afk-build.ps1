<#
Unattended build of AFK Deck's own tickets (decisions\0021), until the deck can build itself. A copy of
DEVT-Data-Hub's old afk.ps1 (.scratch\hub\), pointed at this repo: its tickets in issues\, its check
the unittest run, its sessions' permissions session-settings.json.

    powershell -NoProfile -ExecutionPolicy Bypass -File afk-build.ps1 -Detach -Tickets 04,05,06 [-Resume <session id>]

-Detach starts the run headless: a hidden process outside the terminal (and outside any Claude
session), so closing either does not stop it. Watch it with afk-build-progress.ps1.

Each ticket in -Tickets runs, in the order given, in a fresh `claude -p` session that never waits on
a prompt. A session the usage limit stops waits for the reset time it names, or carries on at once
when another account logs in. A session whose login is refused waits for a new /login. A /login in
the middle of a session needs nothing: the session carries on. After each one the run stops unless:
the session ended cleanly, a new commit sits on top of the one before, the ticket's Status line
changed, nothing is left uncommitted, and the unittest run shows no failing test that was not
failing when the run started (and still prints its "Ran N tests" line). A ticket whose Status says
`held` does not stop the run; a later ticket blocked by it is skipped. Logs:
out\afk-build\<start time>\, which git ignores; state.json there is what afk-build-progress.ps1 reads.

-Adopt <pid> -Logs <dir>: the first ticket's session is already running as <pid>, started by an
earlier run whose logs are <dir>; this run waits for it and checks it, then goes on.
#>
param(
    # In the order to build: number order meets every ticket's Blocked by.
    [string[]]$Tickets = @('04', '05', '06', '07', '08', '09', '10', '11', '12', '13', '14', '15', '16'),
    [int]$TicketHours = 8,
    # The session id of the first ticket, if a limit or a stop cut it short: it carries on, work kept.
    [string]$Resume = '',
    [switch]$Detach,
    [int]$Adopt = 0,
    [string]$Logs = '',
    # Tickets an earlier run in the same -Logs already built: listed as finished, not run again.
    [string[]]$Before = @(),
    # Run in a build lane's folder (make-lane.ps1): its sessions commit on lane-<x> and never merge.
    [ValidateSet('', 'a', 'b', 'c')][string]$Lane = ''
)
$ErrorActionPreference = 'Stop'
# powershell -File hands "57,59,58" over as one string.
$Tickets = @($Tickets | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$Before  = @($Before  | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })

$here      = $PSScriptRoot
$repo      = $here
$issues    = Join-Path $here 'issues'
$settings  = Join-Path $here 'session-settings.json'
$python    = Join-Path $here 'python\python.exe'
$claude    = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
if (-not $Logs) { $Logs = Join-Path $here ('out\afk-build\' + (Get-Date -Format 'yyyy-MM-dd_HHmm')) }

if ($Detach) {
    # Relaunch this script hidden, through WMI, so it is nobody's child: no window, no terminal or
    # Claude session it dies with. It starts with a fresh environment (no AI_AGENT markers).
    $args2 = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ('"' + $PSCommandPath + '"'),
               '-Tickets', ($Tickets -join ','), '-TicketHours', $TicketHours, '-Logs', ('"' + $Logs + '"'))
    if ($Resume) { $args2 += @('-Resume', $Resume) }
    if ($Adopt)  { $args2 += @('-Adopt', $Adopt) }
    if ($Before) { $args2 += @('-Before', ($Before -join ',')) }
    if ($Lane)   { $args2 += @('-Lane', $Lane) }
    New-Item -ItemType Directory -Force $Logs | Out-Null
    # What the hidden runner prints, errors included. One file per start: a session started by an
    # earlier runner inherits that runner's handle on its file, so an adopting runner could not open it.
    $console = Join-Path $Logs ('console-' + (Get-Date -Format 'HHmmss') + '.txt')
    $startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
    $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = 'cmd.exe /c powershell.exe ' + ($args2 -join ' ') + ' >> "' + $console + '" 2>&1'
        CurrentDirectory = $repo; ProcessStartupInformation = $startup }
    if ($r.ReturnValue -ne 0) { Write-Host "Could not start the headless run (WMI code $($r.ReturnValue))."; exit 1 }
    Write-Host "Headless run started, process $($r.ProcessId). Logs: $Logs"
    Write-Host 'Progress: powershell -NoProfile -ExecutionPolicy Bypass -File afk-build-progress.ps1'
    exit 0
}

New-Item -ItemType Directory -Force $Logs | Out-Null
$runLog    = Join-Path $Logs 'run.log'
$noInput   = Join-Path $Logs 'empty-stdin.txt'
$stateFile = Join-Path $Logs 'state.json'
if (-not (Test-Path -LiteralPath $noInput)) { [IO.File]::WriteAllText($noInput, '') }   # an adopted session holds it open

# What afk-build-progress.ps1 shows: the run, and each ticket's state (waiting, running, limit,
# finished, held, skipped, stopped).
# A run carried on in the same logs (-Adopt, -Before) started at run.log's first line.
$firstLine = if (Test-Path -LiteralPath $runLog) { Get-Content -LiteralPath $runLog -TotalCount 1 } else { '' }
$runStart = if ($firstLine -match '^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})') { ([datetime]$Matches[1]).ToString('s') } else { Get-Date -Format s }
$state = [ordered]@{ pid = $PID; logs = $Logs; started = $runStart; outcome = 'running'; reason = '';
                     ended = ''; current = ''; tickets = @() }
function Save-State {
    $json = $state | ConvertTo-Json -Depth 5
    for ($i = 0; $i -lt 5; $i++) {
        try { [IO.File]::WriteAllText($stateFile, $json, (New-Object Text.UTF8Encoding $false)); return }
        catch { Start-Sleep -Milliseconds 200 }
    }
}
function Ticket-State([string]$nn) { $state.tickets | Where-Object { $_.nn -eq $nn } | Select-Object -First 1 }
function Set-Ticket([string]$nn, [hashtable]$values) {
    $t = Ticket-State $nn
    if ($t) { foreach ($k in $values.Keys) { $t[$k] = $values[$k] } }
    Save-State
}

function Say([string]$msg) {
    $line = '{0:yyyy-MM-dd HH:mm:ss}  {1}' -f (Get-Date), $msg
    Write-Host $line
    # A reader holding run.log without write sharing once killed the runner between two tickets.
    # Retry for up to 15 s, then carry on without the line rather than die. Watch with
    # `Get-Content -Wait` or afk-build-progress.ps1, never `tail -F`.
    for ($i = 0; $i -lt 30; $i++) {
        try { Add-Content -LiteralPath $runLog -Value $line -Encoding utf8 -ErrorAction Stop; return }
        catch { Start-Sleep -Milliseconds 500 }
    }
}
function Stop-Run([string]$why) {
    Say "STOPPED: $why"
    Say "Logs: $Logs"
    if ($state.current) { Set-Ticket $state.current @{ state = 'stopped'; ended = (Get-Date -Format s) } }
    $state.outcome = 'stopped'; $state.reason = $why; $state.ended = (Get-Date -Format s); Save-State
    [void][Afk.Power]::SetThreadExecutionState([uint32]2147483648)
    exit 1
}
function RepoGit { & git -C $repo @args }
function Status-Line([string]$file) {
    $m = Select-String -LiteralPath $file -Pattern '^\*\*Status:\*\*' | Select-Object -First 1
    if ($m) { $m.Line } else { '' }
}
function Quote([string]$s) { '"' + ($s -replace '"', '\"') + '"' }
function Limit-Reset([string]$text) {
    # "You've hit your session limit, resets 5:40am (Asia/Taipei)": wait until 3 minutes after.
    $m = [regex]::Match($text, 'resets\s+(\d{1,2})(?::(\d{2}))?\s*([ap]m)', 'IgnoreCase')
    if (-not $m.Success) { return (Get-Date).AddMinutes(30) }
    $hour = [int]$m.Groups[1].Value % 12
    if ($m.Groups[3].Value -ieq 'pm') { $hour += 12 }
    $minute = if ($m.Groups[2].Success) { [int]$m.Groups[2].Value } else { 0 }
    $at = (Get-Date).Date.AddHours($hour).AddMinutes($minute)
    if ($at -lt (Get-Date)) { $at = $at.AddDays(1) }
    $at.AddMinutes(3)
}
# The Claude account logged in now (~/.claude.json) and when the login was last written
# (~/.claude/.credentials.json). Marvin switches accounts with /login in any Claude window while a
# run waits or works; the next session, or the carried-on one, starts under whatever is logged in.
# The email is read with a pattern, not ConvertFrom-Json: Windows PowerShell 5.1 refuses the whole
# file when two keys differ only in case (a folder listed as Desktop and desktop), and the account
# then read blank, so a /login at a usage limit went unseen.
function Read-Email([string]$text) {
    [regex]::Match($text, '"oauthAccount"\s*:\s*\{[^{}]*?"emailAddress"\s*:\s*"([^"]+)"').Groups[1].Value
}
function Current-Login {
    $email = try { Read-Email ([IO.File]::ReadAllText((Join-Path $env:USERPROFILE '.claude.json'))) } catch { '' }
    $cred = Join-Path $env:USERPROFILE '.claude\.credentials.json'
    $stamp = if (Test-Path -LiteralPath $cred) { (Get-Item -LiteralPath $cred).LastWriteTimeUtc.Ticks } else { 0 }
    @{ Email = "$email"; Stamp = $stamp }
}
# A session refused for its login: logged out, switched mid-session, a token revoked or expired.
$authPattern = 'Please run /login|Invalid API key|invalid x-api-key|OAuth token|authentication_error|Not logged in|token (has )?(expired|been revoked)'
# The repo's check, the unittest run: the names of its failing tests, and its "Ran N tests" line
# (missing when the run itself broke, which fails the ticket: decisions\0018).
$failingTest = '^(?:FAIL|ERROR): (.+)$'
function Read-Test([string[]]$text) {
    $failing = @($text | ForEach-Object { if ($_ -match $failingTest) { $Matches[1].Trim() } } | Sort-Object -Unique)
    $ran = $text | Where-Object { $_ -match '^Ran \d+ tests?' } | Select-Object -Last 1
    $verdict = $text | Where-Object { $_ -match '^(OK|FAILED)\b' } | Select-Object -Last 1
    @{ Failing = $failing; Line = $(if ($ran) { "$ran, $verdict" } else { '' }) }
}
function Unit-Test([string]$name) {
    $out = Join-Path $Logs "$name-test.txt"
    $err = Join-Path $Logs "$name-test-stderr.txt"
    $p = Start-Process -FilePath $python -ArgumentList '-B -m unittest discover -s tests -t .' -WorkingDirectory $repo `
        -NoNewWindow -PassThru -Wait -RedirectStandardInput $noInput -RedirectStandardOutput $out -RedirectStandardError $err
    $r = Read-Test @(Get-Content -LiteralPath $out, $err -Encoding utf8 -ErrorAction SilentlyContinue)
    if (-not $r.Line) { $r.Missing = $true; $r.Line = "no 'Ran N tests' line (see $err)" }
    $r
}

# SHL's app control denies claude.exe when it sees it was started by an AI agent (an IT bug; IT
# allows this workaround). Clearing the markers also keeps a parent Claude session's state out.
foreach ($name in 'AI_AGENT', '__PM_AI_MONITORED', 'CLAUDECODE', 'CLAUDE_PID') { Remove-Item "env:$name" -ErrorAction SilentlyContinue }
Get-ChildItem env: | Where-Object { $_.Name -like 'CLAUDE_CODE_*' } | ForEach-Object { Remove-Item "env:$($_.Name)" -ErrorAction SilentlyContinue }

# Keep Windows awake while the run lasts (released on exit). Closing the lid can still sleep it.
Add-Type -Namespace Afk -Name Power -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint esFlags);
'@
[void][Afk.Power]::SetThreadExecutionState([uint32]2147483649)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED

Say ("Unattended build of tickets " + ($Tickets -join ', ') + ". Repo: $repo. Process $PID" +
     $(if ($Adopt) { ", adopting the session running as process $Adopt" } else { '' }))

foreach ($nn in $Before) {
    $f = Get-ChildItem -LiteralPath $issues -Filter "$nn-*.md" | Select-Object -First 1
    if (-not $f) { continue }
    $title = Select-String -LiteralPath $f.FullName -Pattern '^# \d{2,3}: (.+)$' | Select-Object -First 1
    $done = Select-String -LiteralPath $runLog -Pattern "^(\S+ \S+)  Ticket ${nn}: finished in (\S+)\. (.*)$" -ErrorAction SilentlyContinue | Select-Object -Last 1
    $begun = Select-String -LiteralPath $runLog -Pattern "^(\S+ \S+)  Ticket $nn \(" -ErrorAction SilentlyContinue | Select-Object -First 1
    $statusNow = (Status-Line $f.FullName) -replace '^\*\*Status:\*\*\s*', ''
    $state.tickets += [ordered]@{ nn = $nn; file = $f.Name; title = $(if ($title) { $title.Matches[0].Groups[1].Value } else { $f.BaseName });
                                 rebuilds = $false; state = $(if ($statusNow -match '^held') { 'held' } else { 'finished' })
                                 started = $(if ($begun) { ([datetime]$begun.Matches[0].Groups[1].Value).ToString('s') } else { '' })
                                 ended = $(if ($done) { ([datetime]$done.Matches[0].Groups[1].Value).ToString('s') } else { '' })
                                 status = $statusNow; note = 'built by the earlier run in these logs' }
}

# Ticket files come from the issues folder, by number.
$files = @()
foreach ($nn in $Tickets) {
    if ($nn -notmatch '^\d{2,3}$') { Stop-Run "ticket number '$nn' is not two or three digits" }
    $f = @(Get-ChildItem -LiteralPath $issues -Filter "$nn-*.md")
    if ($f.Count -ne 1) { Stop-Run "ticket $nn has $($f.Count) files in $issues" }
    $files += $f[0]
    $title = Select-String -LiteralPath $f[0].FullName -Pattern '^# \d{2,3}: (.+)$' | Select-Object -First 1
    $state.tickets += [ordered]@{ nn = $nn; file = $f[0].Name; title = $(if ($title) { $title.Matches[0].Groups[1].Value } else { $f[0].BaseName });
                                 rebuilds = $false; state = 'waiting'; started = ''; ended = ''; status = ''; note = '' }
}
Save-State
Say ('Tickets: ' + ($files.Name -join ', '))

if (-not (Test-Path -LiteralPath $claude)) { Stop-Run "claude.exe not found at $claude" }
if (-not (Test-Path -LiteralPath $python)) { Stop-Run "the deck's Python not found at $($python); run make-python.ps1" }

$adopted = $null
if ($Adopt) {
    # The earlier run's line "Ticket NN (...): starting. HEAD abc1234; **Status:** ..." gives what
    # the adopted session started from.
    $first = ($files[0].Name -split '-', 2)[0]
    $line = Select-String -LiteralPath $runLog -Pattern "^(\S+ \S+)  Ticket $first \(.*\): starting\. HEAD ([0-9a-f]{7}); (.*)$" |
        Select-Object -Last 1
    if (-not $line) { Stop-Run "run.log in $Logs has no start line for ticket $first to adopt" }
    $g = $line.Matches[0].Groups
    $adopted = @{ Started = [datetime]$g[1].Value; Head = (RepoGit rev-parse $g[2].Value); Status = $g[3].Value
                  Process = (Get-Process -Id $Adopt -ErrorAction SilentlyContinue) }
    if ($adopted.Process) { $null = $adopted.Process.Handle }
    # Its own files in the tree are its work, not left over from before.
    $atStart = @(RepoGit status --porcelain | Where-Object { $_ -like '`?`? *' -and
        (Get-Item -LiteralPath (Join-Path $repo $_.Substring(3).Trim('"'))).LastWriteTime -lt $adopted.Started })
} else {
    $atStart = @(RepoGit status --porcelain)
    if ($Resume) {
        # The carried-on ticket's own work is in the tree. Only untracked files older than its session
        # are ignored; the session's saved transcript gives its start.
        $saved = Get-ChildItem -LiteralPath (Join-Path $env:USERPROFILE '.claude\projects') -Recurse -Filter "$Resume.jsonl" |
            Select-Object -First 1
        if (-not $saved) { Stop-Run "no saved session $Resume to carry on" }
        $atStart = @($atStart | Where-Object {
            $_ -like '`?`? *' -and (Get-Item -LiteralPath (Join-Path $repo $_.Substring(3).Trim('"'))).LastWriteTime -lt $saved.CreationTime })
    } elseif ($atStart | Where-Object { $_ -notlike '`?`? *' }) {
        Stop-Run 'the working tree has uncommitted changes; commit them first'
    }
}
if ($atStart) { Say ('Untracked before the run, ignored: ' + (($atStart | ForEach-Object { $_.Substring(3) }) -join ', ')) }
function Left-Over { @(RepoGit status --porcelain) | Where-Object { $atStart -notcontains $_ } }

# The baseline comes from the run that started before any ticket's change, if this one adopted it.
$startTest = Join-Path $Logs 'start-test-stderr.txt'
if ($adopted -and (Test-Path -LiteralPath $startTest)) {
    $baseline = Read-Test @(Get-Content -LiteralPath (Join-Path $Logs 'start-test.txt'), $startTest -Encoding utf8 -ErrorAction SilentlyContinue)
} else {
    $baseline = Unit-Test 'start'
}
Say ("Tests at the start: $($baseline.Line). Failing: " + $(if ($baseline.Failing) { $baseline.Failing -join ', ' } else { 'none' }))

$port = @{ a = 8767; b = 8768; c = 8769 }[$Lane]
$where = if ($Lane) {
    "You are in build lane $Lane (CLAUDE.md ""Parallel lanes""), run unattended: stay in this folder and commit on its branch " +
    "lane-$Lane. Do not merge, claim or touch main or another lane: the lanes are merged when all of them end. Your sample " +
    "deck runs on port $($port) (make-lane.ps1 $Lane remakes the sample, afk-deck.bat out\sample-settings.json starts it); " +
    "never start a deck on another port."
} else { 'Work in this folder on main: no lanes, no branches.' }
$rules = 'This is an unattended run (afk-build.ps1, decisions\0021): nobody answers questions until it ends. ' +
         'Where the ticket, design.md, decisions\ and CLAUDE.md are silent, take your recommendation and write it under ' +
         'Comments as "decided without Marvin (unattended run)". ' + $where + ' ' +
         'Chrome: use the browser your account lists among this PC''s two (CLAUDE.md "This PC"); neither listed: write ' +
         '"not clicked (unattended run, <the real reason>)" under Comments and check the page through its HTML and endpoints. ' +
         'What only a real usage limit, login or account switch can show is proved on made-up samples; say so under Comments. ' +
         'Close with **Status:** built (unattended run, <YYYY-MM-DD>) and a Comments entry as CLAUDE.md "Sessions" says, ' +
         'commit with git commit -F, and end with a short reply of what you built. No next prompt.'

foreach ($t in $files) {
    $nn = ($t.Name -split '-', 2)[0]   # the number before the first dash: 61, 100 (not its first two characters)
    $state.current = $nn; Save-State

    # A ticket starts only once every ticket it is blocked by is done or built. A held one skips it.
    $blocked = Select-String -LiteralPath $t.FullName -Pattern '^\*\*Blocked by:\*\*' | Select-Object -First 1
    $skip = ''
    if ($blocked) {
        foreach ($b in [regex]::Matches($blocked.Line, '\b\d{2,3}\b')) {
            $dep = Get-ChildItem -LiteralPath $issues -Filter "$($b.Value)-*.md" | Select-Object -First 1
            if (-not $dep) { Stop-Run "ticket $nn is blocked by $($b.Value), whose file is missing" }
            $depStatus = Status-Line $dep.FullName
            if ($depStatus -match '^\*\*Status:\*\* held') { $skip = "blocked by $($dep.Name), which is held"; break }
            if ($depStatus -notmatch '^\*\*Status:\*\* (done|built)') {
                Stop-Run "ticket $nn is blocked by $($dep.Name), which is not done or built"
            }
        }
    }
    if ($skip) {
        Say "Ticket ${nn}: skipped, $skip"
        Set-Ticket $nn @{ state = 'skipped'; note = $skip }
        continue
    }

    $prompt = "/implement issues\$($t.Name)`n`n$rules"
    $carryOn = "You were stopped partway through issues\$($t.Name) (a usage limit, a refused login or a lost connection). " +
               "Carry on from where you stopped, under the same rules.`n`n$rules"
    $reply  = Join-Path $Logs "$nn-reply.md"

    if ($adopted) {
        $headBefore = $adopted.Head; $statusBefore = $adopted.Status; $started = $adopted.Started
        Say "Ticket ${nn}: adopted, running since $($started.ToString('HH:mm')) as process $Adopt. HEAD then $($headBefore.Substring(0, 7))"
    } else {
        $headBefore   = (RepoGit rev-parse HEAD)
        $statusBefore = Status-Line $t.FullName
        $started      = Get-Date
    }
    $session      = $Resume   # only the first ticket of a run can carry on an earlier session
    $Resume       = ''
    if (-not $adopted) {
        Say ("Ticket $nn ($($t.Name)): " + $(if ($session) { "carrying on session $session" } else { 'starting' }) +
             ". HEAD $($headBefore.Substring(0, 7)); $statusBefore")
    }
    Set-Ticket $nn @{ state = 'running'; started = $started.ToString('s'); note = '' }

    # A session stopped by the usage limit waits for the reset, then carries on where it stopped.
    $attempt = 0
    while ($true) {
        $attempt++
        $suffix = if ($attempt -eq 1) { '' } else { "-$attempt" }
        $stream = Join-Path $Logs "$nn-session$suffix.jsonl"
        $errors = Join-Path $Logs "$nn-stderr$suffix.txt"
        $attemptStart = Get-Date
        if ($adopted -and $attempt -eq 1) {
            # The adopted session may be a carried-on one (05-session-2.jsonl): read its own stream,
            # not the first one's, which ends in the limit it carried on from.
            $latest = Get-ChildItem -LiteralPath $Logs -Filter "$nn-session*.jsonl" | Sort-Object LastWriteTime | Select-Object -Last 1
            if ($latest -and $latest.BaseName -match '-session-(\d+)$') {
                $attempt = [int]$Matches[1]
                $stream = $latest.FullName
                $errors = Join-Path $Logs "$nn-stderr-$attempt.txt"
            }
            $p = $adopted.Process
            $attemptStart = $started
        } else {
            $ask = if ($session) { @('--resume', $session, '-p', (Quote $carryOn)) }
                   else { @('-p', (Quote $prompt), '--name', (Quote "afk-deck build ticket $nn")) }
            $argLine = ($ask + @(
                # Marvin, 2026-11-20: "make sure to use Opus 5.5 <medium> on everything".
                '--model', 'claude-opus-5-5', '--effort', 'medium',
                '--permission-mode', 'dontAsk',
                '--permission-prompts', 'none',
                '--settings', (Quote $settings),
                '--chrome',
                '--output-format', 'stream-json', '--verbose'
            )) -join ' '
            $p = Start-Process -FilePath $claude -ArgumentList $argLine -WorkingDirectory $repo -NoNewWindow -PassThru `
                -RedirectStandardInput $noInput -RedirectStandardOutput $stream -RedirectStandardError $errors
            $null = $p.Handle   # without this, Windows PowerShell 5.1 loses the exit code
        }
        # The Claude account logged in when the session started: afk-build-progress.ps1 shows it.
        $login = Current-Login
        $account = $login.Email
        if ($account) { Say "Ticket ${nn}: session account $account" }
        Set-Ticket $nn @{ state = 'running'; note = ''; stream = (Split-Path -Leaf $stream); account = "$account" }

        $deadline = $attemptStart.AddHours($TicketHours)
        if ($p) {
            while (-not $p.WaitForExit(600000)) {
                if ((Get-Date) -gt $deadline) {
                    & taskkill /PID $p.Id /T /F | Out-Null
                    Stop-Run "ticket $nn ran past $TicketHours h and was killed"
                }
                Say ("Ticket {0}: running, {1:hh\:mm} so far" -f $nn, ((Get-Date) - $started))
            }
            $p.WaitForExit()
        }
        $exitCode = if ($p) { $p.ExitCode } else { $null }

        # The session's final reply is the stream's last "result" line.
        $result = Get-Content -LiteralPath $stream -Encoding utf8 -ErrorAction SilentlyContinue |
            Where-Object { $_ -like '{*"type":"result"*' } | Select-Object -Last 1 | ForEach-Object { $_ | ConvertFrom-Json }
        if ($result) { Set-Content -LiteralPath $reply -Value $result.result -Encoding utf8 }
        if ($result -and $result.session_id) { $session = $result.session_id }

        # Every result line counts: the limit message is not always the last one. Only an error result
        # does: a finished reply that quotes a limit or a dropped connection (ticket 07's did) is not one.
        $allResults = @(Get-Content -LiteralPath $stream -Encoding utf8 -ErrorAction SilentlyContinue |
            Where-Object { $_ -like '{*"type":"result"*' } | ForEach-Object { $_ | ConvertFrom-Json })
        if (-not $session) { $session = $allResults | Where-Object { $_.session_id } | Select-Object -Last 1 | ForEach-Object { $_.session_id } }
        $limitHit = $allResults | Where-Object { $_.api_error_status -eq 429 -or ($_.is_error -and "$($_.result)" -match 'hit your .*limit') } | Select-Object -Last 1
        # No internet: wait 10 minutes and carry on, up to 3 hours. A Cloudflare page is the network,
        # not the login: it once waited 4.7 hours for a /login that was never needed.
        $cloudflare = 'Cloudflare|Attention Required'
        $offline = $allResults | Where-Object { $_.is_error -and "$($_.result)" -match "Can't reach the API|ENOTFOUND|ECONNRESET|ETIMEDOUT|EAI_AGAIN|Overloaded|overloaded_error|$cloudflare" } |
            Select-Object -Last 1
        $errText = Get-Content -LiteralPath $errors -Raw -Encoding utf8 -ErrorAction SilentlyContinue
        # Only an error result or a failed exit counts: a finished reply may mention a login in passing.
        $authFail = [bool]($allResults | Where-Object { "$($_.result)" -notmatch $cloudflare -and
                ($_.api_error_status -in 401, 403 -or ($_.is_error -and "$($_.result)" -match $authPattern)) } |
            Select-Object -Last 1) -or ($exitCode -ne 0 -and "$errText" -match $authPattern -and "$errText" -notmatch $cloudflare)
        if (-not $limitHit -and -not $offline -and -not $authFail) { break }
        # A login refused before the session began leaves no session id: the ticket starts afresh.
        if (-not $session -and -not $authFail) { Stop-Run "ticket $nn stopped ($("$($allResults[-1].result)".Trim())) and its session id is unknown" }
        if ($attempt -gt 30) { Stop-Run "ticket $nn was interrupted 30 times" }
        if ($authFail -and -not $limitHit) {
            # Wait for a new login (another account, or the same one again), then carry on.
            $until = (Get-Date).AddHours(12)
            Say ("Ticket {0}: the login was refused (account {1}). Waiting for /login in any Claude window, checking every minute until {2:yyyy-MM-dd HH:mm}" -f
                 $nn, $(if ($account) { $account } else { 'none' }), $until)
            Set-Ticket $nn @{ state = 'limit'; note = 'login refused, waiting for /login' }
            $changed = $false
            while ((Get-Date) -lt $until) {
                Start-Sleep -Seconds 60
                $now = Current-Login
                if ($now.Email -and ($now.Email -ne $login.Email -or $now.Stamp -ne $login.Stamp)) { $changed = $true; break }
            }
            if (-not $changed) { Stop-Run "ticket ${nn}: no new login within 12 hours" }
            Say ("Ticket {0}: logged in as {1}; {2}" -f $nn, (Current-Login).Email,
                 $(if ($session) { "carrying on session $session" } else { 'starting the ticket afresh' }))
            continue
        }
        if ($offline -and -not $limitHit) {
            $until = (Get-Date).AddMinutes(10)
            Say ("Ticket {0}: {1}. Trying again at {2:HH:mm}, carrying on session {3}" -f $nn, "$($offline.result)".Trim(), $until, $session)
            Set-Ticket $nn @{ state = 'limit'; note = ('no connection, trying again at {0:HH:mm}' -f $until) }
            while ((Get-Date) -lt $until) { Start-Sleep -Seconds 60 }
            continue
        }
        $result = $limitHit
        $until = Limit-Reset "$($result.result)"
        Say ("Ticket {0}: {1}. Waiting until {2:yyyy-MM-dd HH:mm}, then carrying on session {3}" -f
             $nn, "$($result.result)".Trim(), $until, $session)
        Set-Ticket $nn @{ state = 'limit'; note = ('usage limit, carrying on at {0:HH:mm}, or at once on another account' -f $until) }
        while ((Get-Date) -lt $until) {
            Start-Sleep -Seconds 60
            # Another account logged in: its limit is its own, so carry on now.
            $now = Current-Login
            if ($now.Email -and $now.Email -ne $account) {
                Say "Ticket ${nn}: account switched from $account to $($now.Email); carrying on session $session now"
                break
            }
        }
    }
    $adopted = $null
    $elapsed = '{0:hh\:mm}' -f ((Get-Date) - $started)

    if ($null -ne $exitCode -and $exitCode -ne 0) { Stop-Run "ticket $nn session exited with code $exitCode after $elapsed (see $errors)" }
    if (-not $result) { Stop-Run "ticket $nn session gave no final reply after $elapsed" }
    if ($result.is_error) { Stop-Run "ticket $nn session ended in error ($($result.subtype)) after $elapsed" }

    $headAfter = (RepoGit rev-parse HEAD)
    if ($headAfter -eq $headBefore) { Stop-Run "ticket $nn made no commit" }
    RepoGit merge-base --is-ancestor $headBefore $headAfter
    if ($LASTEXITCODE -ne 0) { Stop-Run "ticket $nn rewrote history: $headBefore is no longer under HEAD" }
    $statusAfter = Status-Line $t.FullName
    if ($statusAfter -eq $statusBefore) { Stop-Run "ticket $nn's Status line did not change" }
    if (Left-Over) { Stop-Run ("ticket $nn left uncommitted changes: " + ((Left-Over) -join '; ')) }

    $check = Unit-Test $nn
    if ($check.Missing) { Stop-Run "ticket ${nn}: the tests did not run: $($check.Line)" }
    $newFailing = @($check.Failing | Where-Object { $baseline.Failing -notcontains $_ })
    if ($newFailing) { Stop-Run ("ticket $nn breaks tests " + ($newFailing -join ', ') + ": $($check.Line)") }

    $commits = @(RepoGit rev-list "$headBefore..$headAfter").Count
    Say "Ticket ${nn}: finished in $elapsed. $commits commit(s), HEAD $($headAfter.Substring(0, 7)); $statusAfter; tests: $($check.Line)"
    $held = $statusAfter -match '^\*\*Status:\*\* held'
    Set-Ticket $nn @{ state = $(if ($held) { 'held' } else { 'finished' }); ended = (Get-Date -Format s)
                      status = ($statusAfter -replace '^\*\*Status:\*\*\s*', ''); note = "$commits commit(s); tests: $($check.Line)" }
}

Say "Finished. Logs: $Logs"
$state.current = ''; $state.outcome = 'finished'; $state.ended = (Get-Date -Format s); Save-State
[void][Afk.Power]::SetThreadExecutionState([uint32]2147483648)
