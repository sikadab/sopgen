param([string]$out = "audio.wav", [int]$seconds = 900, [string]$stopFile = "")
$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$candidates = @(
  (Join-Path $scriptDir '..\..\vendor\naudio\NAudio.dll'),
  (Join-Path $scriptDir '..\vendor\naudio\NAudio.dll'),
  (Join-Path $scriptDir 'vendor\naudio\NAudio.dll')
)
$naudio = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $naudio) { Write-Error "NAudio.dll 不存在: $($candidates -join '; ')"; exit 2 }
Add-Type -Path $naudio
$netstd = Join-Path $PSHOME 'netstandard.dll'
Add-Type -ReferencedAssemblies @($naudio, $netstd) -TypeDefinition @"
using System;
using NAudio.Wave;
public static class SopRec {
  static WasapiLoopbackCapture cap;
  static WaveFileWriter w;
  public static long Total = 0;
  public static void Start(string path) {
    cap = new WasapiLoopbackCapture();
    w = new WaveFileWriter(path, cap.WaveFormat);
    cap.DataAvailable += (s, e) => { if (e.BytesRecorded > 0) { w.Write(e.Buffer, 0, e.BytesRecorded); Total += e.BytesRecorded; } };
    cap.StartRecording();
  }
  public static long Stop() { cap.StopRecording(); w.Dispose(); cap.Dispose(); return Total; }
}
"@
$sw = [System.Diagnostics.Stopwatch]::StartNew()
[SopRec]::Start($out)
"recording started"
while ($sw.Elapsed.TotalSeconds -lt $seconds) {
  if ($stopFile -and (Test-Path -LiteralPath $stopFile)) { break }
  Start-Sleep -Milliseconds 150
}
$n = [SopRec]::Stop()
"audio done bytes=$n ms=$($sw.ElapsedMilliseconds)"
