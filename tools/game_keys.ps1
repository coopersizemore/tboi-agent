# See what one game shows and press keys in it, when nothing else gets it going:
#   powershell -ExecutionPolicy Bypass -File tools/game_keys.ps1 -Game 2 -Out <file>.png
#   ... -Game 2 -Keys "space" -Out <file>.png        (space enter esc left right up down)
# Takes the focus for about a second, then gives it back. Look first, then one key at a time.
param([Parameter(Mandatory=$true)][int]$Game, [string]$Keys = "", [string]$Out = "", [int]$Wait = 700)
$file = Join-Path $PSScriptRoot "..\data\games\$Game.json"
if (-not (Test-Path $file)) { "game $Game hasn't been opened by scripts/launch_game.ps1"; exit 1 }
$p = Get-Process -Id (Get-Content $file -Raw | ConvertFrom-Json).pid -ErrorAction SilentlyContinue
if (-not $p -or $p.ProcessName -ne 'isaac-ng') { "game $Game is closed"; exit 1 }
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class KW {
  [StructLayout(LayoutKind.Sequential)] public struct R { public int L,T,Rr,B; }
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out R r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
}
"@
[KW]::SetProcessDPIAware() | Out-Null
$h = $p.MainWindowHandle; $was = [KW]::GetForegroundWindow()
[KW]::keybd_event(0x12,0,0,[UIntPtr]::Zero);[KW]::keybd_event(0x12,0,2,[UIntPtr]::Zero)
[KW]::ShowWindow($h,9)|Out-Null;[KW]::SetForegroundWindow($h)|Out-Null;Start-Sleep -Milliseconds 500
if([KW]::GetForegroundWindow() -ne $h){"no focus: nothing sent";exit 2}
$map=@{space=@(0x20,0x39,0);enter=@(0x0D,0x1C,0);esc=@(0x1B,0x01,0);left=@(0x25,0x4B,1);right=@(0x27,0x4D,1);up=@(0x26,0x48,1);down=@(0x28,0x50,1)}
foreach($k in ($Keys -split ',' | ?{$_})){
 if([KW]::GetForegroundWindow() -ne $h){"lost focus before $k";break}
 $m=$map[$k];[KW]::keybd_event($m[0],$m[1],8+$m[2],[UIntPtr]::Zero);Start-Sleep -Milliseconds 100
 [KW]::keybd_event($m[0],$m[1],10+$m[2],[UIntPtr]::Zero);Start-Sleep -Milliseconds $Wait }
if($Out){$r=New-Object KW+R;[KW]::GetWindowRect($h,[ref]$r)|Out-Null
 $b=New-Object Drawing.Bitmap(($r.Rr-$r.L),($r.B-$r.T));$g=[Drawing.Graphics]::FromImage($b);$g.CopyFromScreen($r.L,$r.T,0,0,$b.Size)
 $s=New-Object Drawing.Bitmap($b,[int]($b.Width*600/$b.Height),600);$s.Save($Out);"shot $($b.Width)x$($b.Height)"}
[KW]::SetForegroundWindow($was) | Out-Null
