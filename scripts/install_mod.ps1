# Link this repo's mod/ folder into the game's mods folder as "isaac_agent".
# A directory junction needs no admin rights, and edits in mod/ show up in the
# game right away (reload in-game with the console command `luamod isaac_agent`).
#
#   powershell -ExecutionPolicy Bypass -File scripts/install_mod.ps1
#   powershell -ExecutionPolicy Bypass -File scripts/install_mod.ps1 -Uninstall
param(
    [string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth",
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$ModsDir = Join-Path $GameDir "mods"
$Link = Join-Path $ModsDir "isaac_agent"
$Source = (Resolve-Path (Join-Path $PSScriptRoot "..\mod")).Path

if (-not (Test-Path $ModsDir)) { throw "Mods folder not found: $ModsDir (pass -GameDir)" }

if ($Uninstall) {
    if (Test-Path $Link) {
        # Removing a junction removes the link only, not the files in mod/.
        (Get-Item $Link).Delete()
        Write-Output "Removed $Link"
    } else {
        Write-Output "Nothing to remove at $Link"
    }
    exit 0
}

if (Test-Path $Link) {
    $item = Get-Item $Link
    if ($item.LinkType -eq "Junction" -and $item.Target -contains $Source) {
        Write-Output "Already linked: $Link -> $Source"
        exit 0
    }
    throw "$Link already exists and is not a junction to $Source. Remove it first."
}

New-Item -ItemType Junction -Path $Link -Target $Source | Out-Null
Write-Output "Linked $Link -> $Source"
Write-Output ""
Write-Output "Other mods in $ModsDir (disable them in the in-game Mods menu while --luadebug is on):"
Get-ChildItem $ModsDir -Directory | Where-Object { $_.Name -ne "isaac_agent" } |
    ForEach-Object { "  " + $_.Name }
