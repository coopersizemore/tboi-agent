# Link a mod folder into the game's mods folder as "isaac_agent". A directory junction
# needs no admin rights.
#
# By default it links the release folder data/mod, which holds mod/ as of a commit
# (`python -m tools.mod_release`): merging or editing mod/ then doesn't touch running
# games. -Dev links this checkout's own mod/, so edits show up in the game right away.
# Either way an open game reloads with the console command `luamod isaac_agent`.
#
#   powershell -ExecutionPolicy Bypass -File scripts/install_mod.ps1
#   powershell -ExecutionPolicy Bypass -File scripts/install_mod.ps1 -Dev
#   powershell -ExecutionPolicy Bypass -File scripts/install_mod.ps1 -Uninstall
param(
    [string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth",
    [switch]$Dev,
    [switch]$Uninstall,
    [string]$Python = ""      # for the export; default: the repo's venv, else `uv run python`
)

$ErrorActionPreference = "Stop"
$ModsDir = Join-Path $GameDir "mods"
$Link = Join-Path $ModsDir "isaac_agent"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Checkout = Join-Path $Root "mod"
$Release = Join-Path $Root "data\mod"

if (-not (Test-Path $ModsDir)) { throw "Mods folder not found: $ModsDir (pass -GameDir)" }

# -Force, not Test-Path: a junction whose target is gone must be seen too.
$item = Get-Item -LiteralPath $Link -Force -ErrorAction SilentlyContinue
$target = $null
if ($item -and $item.LinkType -eq "Junction") {
    $target = ([string]($item.Target | Select-Object -First 1)).TrimEnd('\')
}

if ($Uninstall) {
    if (-not $item) { Write-Output "Nothing to remove at $Link"; exit 0 }
    if (-not $target) { throw "$Link is not a junction; not touching it." }
    # Removing a junction removes the link only, not the files it points to.
    $item.Delete()
    Write-Output "Removed $Link"
    exit 0
}

$Source = if ($Dev) { $Checkout } else { $Release }

# Refuse before doing anything: only a junction to one of our two folders is switched.
if ($item -and -not ($target -and ($target -eq $Checkout -or $target -eq $Release))) {
    throw "$Link already exists and is not a junction to $Checkout or $Release. Remove it first."
}

if (-not $Dev -and -not (Test-Path (Join-Path $Release "release.json"))) {
    $venv = Join-Path $Root ".venv\Scripts\python.exe"
    Push-Location $Root
    try {
        if ($Python) { & $Python -m tools.mod_release --quiet }
        elseif (Test-Path $venv) { & $venv -m tools.mod_release --quiet }
        else { & uv run python -m tools.mod_release --quiet }
        if ($LASTEXITCODE -ne 0) { throw "Exporting the mod failed; nothing was linked." }
    } finally { Pop-Location }
}

if ($target -eq $Source) {
    Write-Output "Already linked: $Link -> $Source"
    exit 0
}
if ($item) {
    $item.Delete()      # the link only
    Write-Output "Unlinked $target"
}
New-Item -ItemType Junction -Path $Link -Target $Source | Out-Null
Write-Output "Linked $Link -> $Source"
if (-not $Dev) { Write-Output "To update it after a commit: python -m tools.mod_release" }
Write-Output "Open games need ``luamod isaac_agent`` in the console, or a restart."
Write-Output ""
Write-Output "Other mods in $ModsDir (disable them in the in-game Mods menu while --luadebug is on):"
Get-ChildItem $ModsDir -Directory | Where-Object { $_.Name -ne "isaac_agent" } |
    ForEach-Object { "  " + $_.Name }
