# Open a copy of the game for the bot (docs/several-games.md). No arguments needed: it opens
# game 1, or the first of games 2 to 4 that isn't open yet.
#
#   powershell -ExecutionPolicy Bypass -File scripts/launch_game.ps1
#
# Ports and save slots are below, the same as in bridge/games.py. Slot 1 of Steam's saves is
# yours. Start a run in the new copy: the eval queue does the rest.
#
# Steam must be running. SteamAppId/SteamGameId let another copy start: without them the exe
# hands over to the copy that is already open.
#
# Steam's saves have three slots, so games 3 and 4 use another set of three: the game's own files
# in Documents, which it takes when options.ini says SteamCloud=0. All copies share that file, so
# this script sets it just for the start, checks in the game's log that the new copy really left
# Steam's saves alone (else it closes it again), and puts the setting back. A copy may write its
# settings when it closes, so a hidden watcher puts it back then, too. Slot 1 of
# that set stays empty, so that you'd notice at once if the setting were ever left off.
param(
    [ValidateRange(0, 4)][int]$Game = 0,           # 0: the first that isn't open
    [int]$Port = 0,                                # another port, for tests (not 8124)
    [switch]$Force,                                # even if memory is short
    [string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth",
    [string]$Exe = "isaac-ng.exe",
    [string]$SaveDir = (Join-Path $env:USERPROFILE "Documents\My Games\Binding of Isaac Repentance+"),
    [string]$Notes = (Join-Path $PSScriptRoot "..\data\games"),
    [string]$Steam = "steam",                      # its process
    [int]$WaitSeconds = 8,
    [int]$ProofSeconds = 120,
    [int]$WatchId = 0                              # internal: put the setting back when this ends
)

$ErrorActionPreference = "Stop"
$Ports = @{ 1 = 8123; 2 = 8125; 3 = 8126; 4 = 8127 }
$Slots = @{ 1 = 2; 2 = 3; 3 = 2; 4 = 3 }
$OwnSaves = 3, 4                                   # not Steam's slots: files in $SaveDir
$NeedMB = 2500                                     # a game takes 0.8 GB, its eval 0.6 GB
$Options = Join-Path $SaveDir "options.ini"
$Log = Join-Path $SaveDir "log.txt"
$Latin1 = [Text.Encoding]::GetEncoding(28591)      # keeps every byte

function Set-SteamCloud([int]$Value) {
    # True if the file said something else.
    for ($i = 0; ; $i++) {
        try {
            $text = [IO.File]::ReadAllText($Options, $Latin1)
            $new = [regex]::Replace($text, '(?m)^SteamCloud=\d+', "SteamCloud=$Value")
            if ($new -notmatch "(?m)^SteamCloud=$Value") { throw "No SteamCloud setting in $Options" }
            if ($new -ceq $text) { return $false }
            [IO.File]::WriteAllText($Options, $new, $Latin1)
            return $true
        } catch [IO.IOException] {
            if ($i -ge 20) { throw }
            Start-Sleep -Milliseconds 100
        }
    }
}

function Clear-Log {
    # Every copy starts this shared file afresh. Doing it now means all that's in it later is new.
    if (-not (Test-Path $Log)) { return }
    $f = [IO.File]::Open($Log, "Open", "Write", "ReadWrite, Delete")
    try { $f.SetLength(0) } finally { $f.Dispose() }
}

function Read-Log {
    if (-not (Test-Path $Log)) { return "" }
    $f = [IO.File]::Open($Log, "Open", "Read", "ReadWrite, Delete")
    try { return (New-Object IO.StreamReader($f, $Latin1)).ReadToEnd() } finally { $f.Dispose() }
}

if ($WatchId) {
    Wait-Process -Id $WatchId -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
    Set-SteamCloud 1 | Out-Null
    exit 0
}

$Path = Join-Path $GameDir $Exe
if (-not (Test-Path $Path)) { throw "Game not found: $Path (pass -GameDir)" }
if (-not (Get-Process $Steam -ErrorAction SilentlyContinue)) { throw "Start Steam first." }

# Games 2 to 4 are noted in <game>.json; any other open copy (started from Steam, say) is game 1.
$open = @(Get-Process ([IO.Path]::GetFileNameWithoutExtension($Exe)) -ErrorAction SilentlyContinue |
    ForEach-Object { $_.Id })
$isOpen = @{}
$others = @()
foreach ($n in 2..4) {
    $isOpen[$n] = $false
    $note = Join-Path $Notes "$n.json"
    if (Test-Path $note) {
        $id = (Get-Content $note -Raw | ConvertFrom-Json).pid
        if ($open -contains $id) { $isOpen[$n] = $true; $others += $id }
    }
}
$isOpen[1] = [bool]@($open | Where-Object { $others -notcontains $_ }).Count

if ($Port) {
    if ($Port -eq 8124) { throw "8124 is the eval queue's lock (eval/evalq.py). Use another." }
    if ($Port -lt 1024 -or $Port -gt 65535) { throw "Not a usable port: $Port" }
    if ($Ports.Values -contains $Port) {
        $Game = ($Ports.GetEnumerator() | Where-Object { $_.Value -eq $Port }).Key
    }
}
if (-not $Port -or $Game) {
    if (-not $Game) {
        $Game = 1..4 | Where-Object { -not $isOpen[$_] } | Select-Object -First 1
        if (-not $Game) { throw "All four games are open already." }
    }
    if ($isOpen[$Game]) { throw "Game $Game is open already." }
    $Port = $Ports[$Game]
}
$own = $OwnSaves -contains $Game
$save = Join-Path $SaveDir "persistentgamedata$($Slots[$Game]).dat"
if ($own -and -not (Test-Path $save)) {
    throw "Game $Game has no save yet. Once, with games 3 and 4 closed: uv run python -m tools.save_slots --extra same"
}
$free = [int]((Get-CimInstance Win32_OperatingSystem).FreeVirtualMemory / 1024)
if ($free -lt $NeedMB -and -not $Force) {
    throw "Only $free MB of memory left to give out; another game and its eval need about 1500. Close something, or pass -Force."
}

$vars = @{ SteamAppId = "250900"; SteamGameId = "250900"; ISAAC_AGENT_PORT = "$Port" }
$old = @{}
$p = $null
$proven = $false
try {
    if ($own) { Set-SteamCloud 0 | Out-Null }
    elseif ((Test-Path $Options) -and (Set-SteamCloud 1)) {
        Write-Output "options.ini had Steam Cloud off, left by game 3 or 4: it's on again."
    }
    if ($own) { Clear-Log }
    try {
        foreach ($k in $vars.Keys) {
            $old[$k] = [Environment]::GetEnvironmentVariable($k)
            [Environment]::SetEnvironmentVariable($k, $vars[$k])
        }
        $p = Start-Process -FilePath $Path -ArgumentList "--luadebug" -WorkingDirectory $GameDir -PassThru
    } finally {
        foreach ($k in $old.Keys) { [Environment]::SetEnvironmentVariable($k, $old[$k]) }
    }
    if ($p.WaitForExit($WaitSeconds * 1000)) {
        throw "The new copy closed again (exit code $($p.ExitCode)): Steam may have handed over to an open one."
    }
    if ($own) {
        Write-Output "Checking which saves the new copy uses. If it waits at the title screen, press a key there, but don't choose a slot yet."
        $end = (Get-Date).AddSeconds($ProofSeconds)
        while (-not $proven) {
            $now = Read-Log
            if ($now -match "Loading PersistentData \d from SteamCloud") {
                throw "The new copy went for Steam's saves, where yours are, so it was closed again."
            }
            $proven = $now -match "Loading PersistentData \d from local folder"
            if ($proven) { break }
            if ($p.HasExited) { throw "The new copy closed (exit code $($p.ExitCode))." }
            if ((Get-Date) -gt $end) { throw "The game's log doesn't say which saves the new copy uses, so it was closed again." }
            Start-Sleep -Milliseconds 300
        }
    }
} finally {
    if ($own) {
        if ($p -and -not $proven -and -not $p.HasExited) { $p.Kill(); $p.WaitForExit(5000) | Out-Null }
        Set-SteamCloud 1 | Out-Null
        if ($proven) {
            $a = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -WatchId $($p.Id) -SaveDir `"$SaveDir`""
            Start-Process powershell -WindowStyle Hidden -ArgumentList $a
        }
    }
}

if ($Game) {
    New-Item -ItemType Directory -Force $Notes | Out-Null
    [IO.File]::WriteAllText((Join-Path (Resolve-Path $Notes).Path "$Game.json"),
        "{`"pid`": $($p.Id), `"port`": $Port}")
    Write-Output "Game $Game is open (process $($p.Id), port $Port)."
    Write-Output "Now choose SAVE SLOT $($Slots[$Game]) and start a run."
    if ($own) { Write-Output "Its slots are a set of their own, not Steam's: none of your saves are in this copy." }
    else { Write-Output "Slot 1 is yours: the bot never plays there." }
} else {
    Write-Output "A copy is open on port $Port (process $($p.Id)). Use a save slot no other copy is using."
}
if ($Port -ne 8123) { Write-Output "In the run, the status line at the bottom must say 'port $Port'." }
