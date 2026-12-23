param(
  [string]$dir = "capture_frames",
  [int]$seconds = 900,
  [int]$intervalMs = 1850,
  [long]$hwnd = 0
)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Diagnostics;
public class PWCap {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdc, uint nFlags);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr h, int n);
  public struct RECT { public int L,T,R,B; }
  public static IntPtr FindDing() {
    IntPtr best = IntPtr.Zero; long bestArea = 0;
    EnumWindows((h, l) => {
      try {
        if (!IsWindowVisible(h)) return true;
        RECT r; if (!GetWindowRect(h, out r)) return true;
        int w = r.R - r.L, hh = r.B - r.T;
        if (w < 600 || hh < 400) return true;
        uint pid; GetWindowThreadProcessId(h, out pid);
        Process p = Process.GetProcessById((int)pid);
        string n = (p.ProcessName ?? "").ToLowerInvariant();
        if (n.Contains("ding")) {
          long area = (long)w * hh;
          if (area > bestArea) { bestArea = area; best = h; }
        }
      } catch { }
      return true;
    }, IntPtr.Zero);
    return best;
  }
}
"@
[PWCap]::SetProcessDPIAware() | Out-Null
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$log = Join-Path $dir 'index.csv'
"idx,ms,file" | Out-File -FilePath $log -Encoding utf8
$h = [IntPtr]::Zero
if ($hwnd -ne 0) { $h = [IntPtr]$hwnd } else { $h = [PWCap]::FindDing() }
if ($h -eq [IntPtr]::Zero) {
  $procs = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.ProcessName -match 'ding' }
  foreach ($p in $procs) { $h = [IntPtr]$p.MainWindowHandle; break }
}
if ($h -eq [IntPtr]::Zero) { Write-Error "未找到钉钉窗口，请用 -hwnd 指定窗口句柄"; exit 2 }
"window hwnd=$h"
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$i = 0
while ($sw.Elapsed.TotalSeconds -lt $seconds) {
  if ([PWCap]::IsIconic($h)) { [PWCap]::ShowWindowAsync($h, 9) | Out-Null; Start-Sleep -Milliseconds 700 }
  $r = New-Object PWCap+RECT
  [PWCap]::GetWindowRect($h, [ref]$r) | Out-Null
  $w = $r.R - $r.L; $hh = $r.B - $r.T
  if ($w -gt 500 -and $hh -gt 400) {
    try {
      $bmp = New-Object System.Drawing.Bitmap $w, $hh
      $g = [System.Drawing.Graphics]::FromImage($bmp)
      $hdc = $g.GetHdc()
      $ok = [PWCap]::PrintWindow($h, $hdc, 2)
      $g.ReleaseHdc($hdc); $g.Dispose()
      if ($ok) {
        $name = "f_{0:D4}.jpg" -f $i
        $bmp.Save((Join-Path $dir $name), [System.Drawing.Imaging.ImageFormat]::Jpeg)
        "$i,$([int]$sw.ElapsedMilliseconds),$name" | Add-Content -Path $log -Encoding utf8
        $i++
      }
      $bmp.Dispose()
    } catch { }
  }
  Start-Sleep -Milliseconds ([int]$intervalMs)
}
"capture done frames=$i"
