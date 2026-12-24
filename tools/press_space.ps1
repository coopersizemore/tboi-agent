# Focus the Isaac window and press space (as a scan code, which is how the game reads keys):
# closes a prompt that has paused the game, and the mod with it. The eval queue runs this when
# the game has gone silent. Prints "no isaac window" if the game isn't running. With several
# games open, -Port says which: the one connected to that bridge.
param([int]$Port = 8123)
Add-Type @"
using System; using System.Runtime.InteropServices;
public class KW {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
}
"@
$all = @(Get-Process isaac-ng -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })
if ($all.Count -gt 1) {
  $mine = @(Get-NetTCPConnection -RemotePort $Port -State Established -ErrorAction SilentlyContinue | ForEach-Object { $_.OwningProcess })
  $all = @($all | Where-Object { $mine -contains $_.Id })
  if (-not $all) { Write-Output "couldn't tell which game is on port ${Port}: no key pressed"; exit 3 }
}
$p = $all | Select-Object -First 1
if (-not $p) { Write-Output "no isaac window"; exit 1 }
$h = $p.MainWindowHandle
# Alt first: Windows then lets a background program take the focus.
[KW]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero); [KW]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)
[KW]::ShowWindow($h, 9) | Out-Null
[KW]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 400
if ([KW]::GetForegroundWindow() -ne $h) { Write-Output "couldn't focus the game: no key pressed"; exit 2 }
[KW]::keybd_event(0x20, 0x39, 8, [UIntPtr]::Zero); Start-Sleep -Milliseconds 100
[KW]::keybd_event(0x20, 0x39, 10, [UIntPtr]::Zero)
Write-Output "pressed space"
