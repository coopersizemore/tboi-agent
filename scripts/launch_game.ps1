# Open a copy of the game for the bot (docs/two-games.md). No arguments needed: it opens game 1,
# or game 2 if game 1 is already open.
#
#   powershell -ExecutionPolicy Bypass -File scripts/launch_game.ps1
#
# Game 1: port 8123, save slot 2. Game 2: port 8125, save slot 3. Slot 1 is yours. (The same
# numbers are in bridge/games.py.) Then start a run in it: the eval queue does the rest.
#
# Steam must be running. SteamAppId/SteamGameId let a second copy start: without them the exe
# hands over to the copy that is already open.
param(
    [ValidateSet(0, 1, 2)][int]$Game = 0,          # 0: the first that isn't open
    [int]$Port = 0,                                # another port, for tests (not 8124)
    [string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth",
    [string]$Exe = "isaac-ng.exe",
    [string]$Notes = (Join-Path $PSScriptRoot "..\data\games"),
    [int]$WaitSeconds = 8
)

$ErrorActionPreference = "Stop"
$Ports = @{ 1 = 8123; 2 = 8125 }
$Slots = @{ 1 = 2; 2 = 3 }
$Path = Join-Path $GameDir $Exe
if (-not (Test-Path $Path)) { throw "Game not found: $Path (pass -GameDir)" }
if (-not (Get-Process steam -ErrorAction SilentlyContinue)) { throw "Start Steam first." }

# Game 2 is the one noted in 2.json; any other open copy (started from Steam, say) is game 1.
$open = @(Get-Process ([IO.Path]::GetFileNameWithoutExtension($Exe)) -ErrorAction SilentlyContinue |
    ForEach-Object { $_.Id })
$second = 0
$note = Join-Path $Notes "2.json"
if (Test-Path $note) {
    $id = (Get-Content $note -Raw | ConvertFrom-Json).pid
    if ($open -contains $id) { $second = $id }
}
$isOpen = @{ 1 = [bool]@($open | Where-Object { $_ -ne $second }).Count; 2 = [bool]$second }

if ($Port) {
    if ($Port -eq 8124) { throw "8124 is the eval queue's lock (eval/evalq.py). Use another." }
    if ($Port -lt 1024 -or $Port -gt 65535) { throw "Not a usable port: $Port" }
    if ($Ports.Values -contains $Port) {
        $Game = ($Ports.GetEnumerator() | Where-Object { $_.Value -eq $Port }).Key
    }
}
if (-not $Port -or $Game) {
    if (-not $Game) {
        if (-not $isOpen[1]) { $Game = 1 } elseif (-not $isOpen[2]) { $Game = 2 }
        else { throw "Both games are open already." }
    }
    if ($isOpen[$Game]) { throw "Game $Game is open already." }
    $Port = $Ports[$Game]
}

$vars = @{ SteamAppId = "250900"; SteamGameId = "250900"; ISAAC_AGENT_PORT = "$Port" }
$old = @{}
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
if ($Game) {
    New-Item -ItemType Directory -Force $Notes | Out-Null
    [IO.File]::WriteAllText((Join-Path (Resolve-Path $Notes).Path "$Game.json"),
        "{`"pid`": $($p.Id), `"port`": $Port}")
    Write-Output "Game $Game is open (process $($p.Id), port $Port)."
    Write-Output "Now choose SAVE SLOT $($Slots[$Game]) and start a run. Slot 1 is yours: the bot never plays there."
} else {
    Write-Output "A copy is open on port $Port (process $($p.Id)). Use a save slot no other copy is using."
}
if ($Port -ne 8123) { Write-Output "In the run, the status line at the bottom must say 'port $Port'." }
