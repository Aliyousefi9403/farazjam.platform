# Faraz Jam label printer - Sony laptop side (Windows 7, PowerShell 2.0 compatible).
# Prints every .fjb label bitmap that appears in the shared label folder on the TE200.
#   Sony-test.bat   prints one test label from this folder (no network needed)
#   Sony-watch.bat  leave running: prints new labels as soon as the office queues them
param([string]$Mode = "test", [string]$Folder = "")
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# --- choose the printer once, remember it in sony-printer.txt
$saved = Join-Path $root "sony-printer.txt"
$all = @([Drawing.Printing.PrinterSettings]::InstalledPrinters)
$queue = ""
if (Test-Path -LiteralPath $saved) { $queue = ([IO.File]::ReadAllText($saved)).Trim() }
if (-not $queue -or -not ($all -contains $queue)) {
  $cands = @($all | Where-Object { $_ -match "TE200|TE 200|TSC" })
  if ($cands.Count -eq 1) { $queue = $cands[0] } else {
    if ($cands.Count -eq 0) { $cands = $all }
    for ($i = 0; $i -lt $cands.Count; $i++) { Write-Host $i "  " $cands[$i] }
    $n = Read-Host "Type the number of the label printer (TE200)"
    if ($n -notmatch '^[0-9]+$' -or [int]$n -ge $cands.Count) { throw "Wrong number" }
    $queue = $cands[[int]$n]
  }
  [IO.File]::WriteAllText($saved, $queue)
}
Write-Host "Printer:" $queue

# --- label size and mode (optional files next to this script)
#   sony-label.txt : "width height gap" in mm, default "60 40 3"
#   sony-mode.txt  : "raw" (default, TSPL straight to the printer) or "driver" (old picture mode)
#   sony-tspl.txt  : extra TSPL lines, e.g. "DIRECTION 0" or "DENSITY 10" or "SHIFT 8"
$lw = 60; $lh = 40; $gap = 3; $sendMode = "raw"; $extra = ""; $fixedSize = $false
$f = Join-Path $root "sony-label.txt"
if (Test-Path -LiteralPath $f) { $p = ([IO.File]::ReadAllText($f)).Trim() -split '\s+'; if ($p.Count -ge 3) { $lw = [double]$p[0]; $lh = [double]$p[1]; $gap = [double]$p[2]; $fixedSize = $true } }
$f = Join-Path $root "sony-mode.txt"
if (Test-Path -LiteralPath $f) { $sendMode = ([IO.File]::ReadAllText($f)).Trim().ToLower() }
$f = Join-Path $root "sony-tspl.txt"
if (Test-Path -LiteralPath $f) { $extra = ([IO.File]::ReadAllText($f)).Trim() }
if ($fixedSize) { Write-Host ("Label: " + $lw + " x " + $lh + " mm, gap " + $gap + " mm, mode " + $sendMode) } else { Write-Host ("Label size: measured by the printer (Sony-calibrate.bat), mode " + $sendMode) }

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class FJRaw {
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
  public class DOCINFO { public string pDocName; public string pOutputFile; public string pDataType; }
  [DllImport("winspool.drv", CharSet = CharSet.Unicode, SetLastError = true)] static extern bool OpenPrinter(string n, out IntPtr h, IntPtr d);
  [DllImport("winspool.drv", SetLastError = true)] static extern bool ClosePrinter(IntPtr h);
  [DllImport("winspool.drv", CharSet = CharSet.Unicode, SetLastError = true)] static extern int StartDocPrinter(IntPtr h, int level, [In] DOCINFO di);
  [DllImport("winspool.drv", SetLastError = true)] static extern bool EndDocPrinter(IntPtr h);
  [DllImport("winspool.drv", SetLastError = true)] static extern bool StartPagePrinter(IntPtr h);
  [DllImport("winspool.drv", SetLastError = true)] static extern bool EndPagePrinter(IntPtr h);
  [DllImport("winspool.drv", SetLastError = true)] static extern bool WritePrinter(IntPtr h, byte[] b, int n, out int w);
  public static void Send(string printer, string doc, byte[] data) {
    IntPtr h;
    if (!OpenPrinter(printer, out h, IntPtr.Zero)) throw new Exception("OpenPrinter failed " + Marshal.GetLastWin32Error());
    try {
      DOCINFO di = new DOCINFO(); di.pDocName = doc; di.pDataType = "RAW";
      if (StartDocPrinter(h, 1, di) == 0) throw new Exception("StartDocPrinter failed " + Marshal.GetLastWin32Error());
      try {
        StartPagePrinter(h);
        int w;
        if (!WritePrinter(h, data, data.Length, out w) || w != data.Length) throw new Exception("WritePrinter failed " + Marshal.GetLastWin32Error());
        EndPagePrinter(h);
      } finally { EndDocPrinter(h); }
    } finally { ClosePrinter(h); }
  }
}
"@

function Tspl($bits) {
  # TSPL: size + gap, then the 480 x 320 bitmap (60 bytes per row; bit 0 = black, 1 = white)
  $enc = [Text.Encoding]::ASCII
  $head = ""
  if ($fixedSize) { $head += "SIZE " + $lw + " mm," + $lh + " mm`r`nGAP " + $gap + " mm,0 mm`r`n" }
  $head += "DIRECTION 1`r`nREFERENCE 0,0`r`nSPEED 4`r`nDENSITY 9`r`nSET TEAR ON`r`n"
  if ($extra) { $head += ($extra -replace "`r?`n", "`r`n") + "`r`n" }
  $head += "CLS`r`nBITMAP 0,0,60,320,0,"
  $tail = "`r`nPRINT 1,1`r`n"
  $ms = New-Object IO.MemoryStream
  $b = $enc.GetBytes($head); $ms.Write($b, 0, $b.Length)
  $ms.Write($bits, 0, $bits.Length)
  $b = $enc.GetBytes($tail); $ms.Write($b, 0, $b.Length)
  return ,$ms.ToArray()
}

function PrintOne($path) {
  $bits = [IO.File]::ReadAllBytes($path)
  if ($bits.Length -ne 19200) { throw "Not a label file: $path" }
  if (Test-Path -LiteralPath (Join-Path $root "sony-invert.txt")) { for ($i = 0; $i -lt $bits.Length; $i++) { $bits[$i] = 255 - $bits[$i] } }
  if ($sendMode -ne "driver") {
    [FJRaw]::Send($queue, "FarazJam " + [IO.Path]::GetFileName($path), (Tspl $bits))
    return
  }
  # old picture mode through the Windows driver
  $mem = New-Object IO.MemoryStream
  $bw = New-Object IO.BinaryWriter($mem)
  $bw.Write([byte]66); $bw.Write([byte]77)
  foreach ($v in @(19262, 0, 62, 40, 480, -320, 65537, 0, 19200, 8000, 8000, 2, 2, 0, 16777215)) { $bw.Write([int]$v) }
  $bw.Write([byte[]]$bits); $bw.Flush(); $mem.Position = 0
  $img = [Drawing.Image]::FromStream($mem)
  $doc = New-Object Drawing.Printing.PrintDocument
  try {
    $doc.PrinterSettings.PrinterName = $queue
    if (-not $doc.PrinterSettings.IsValid) { throw "Printer not available: $queue" }
    $doc.PrintController = New-Object Drawing.Printing.StandardPrintController
    $doc.DocumentName = "FarazJam " + [IO.Path]::GetFileName($path)
    $doc.DefaultPageSettings.Margins = New-Object Drawing.Printing.Margins(0, 0, 0, 0)
    $doc.DefaultPageSettings.PaperSize = New-Object Drawing.Printing.PaperSize("FJ", [int]($lw / 0.254), [int]($lh / 0.254))
    $doc.add_PrintPage({
      param($s, $e)
      $g = $e.Graphics
      $g.PageUnit = [Drawing.GraphicsUnit]::Millimeter
      $g.TranslateTransform(-$e.PageSettings.HardMarginX * 0.254, -$e.PageSettings.HardMarginY * 0.254)
      $g.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::NearestNeighbor
      $g.DrawImage($img, (New-Object Drawing.RectangleF(0, 0, 60, 40)))
      $e.HasMorePages = $false
    })
    $doc.Print()
  } finally { $doc.Dispose(); $img.Dispose(); $bw.Close(); $mem.Close() }
}

if ($Mode -eq "calibrate") {
  # TSPL GAPDETECT: the printer feeds a few labels and learns where each label starts
  if ($fixedSize) { $cmd = "SIZE " + $lw + " mm," + $lh + " mm`r`nGAP " + $gap + " mm,0 mm`r`nGAPDETECT`r`n" } else { $cmd = "GAPDETECT`r`n" }
  [FJRaw]::Send($queue, "FarazJam calibrate", [Text.Encoding]::ASCII.GetBytes($cmd))
  Write-Host "Calibration sent. The printer feeds 2-4 blank labels; then the red light should be off."
  exit
}
if ($Mode -eq "test") {
  PrintOne (Join-Path $root "test.fjb")
  Write-Host "Sent one test label. Check it, then scan its QR with a phone."
  exit
}

if (-not $Folder) {
  $f = Join-Path $root "sony-folder.txt"
  if (Test-Path -LiteralPath $f) { $Folder = ([IO.File]::ReadAllText($f)).Trim() } else { $Folder = "\\192.168.1.150\Salon\FJ-Print" }
}
if (-not (Test-Path -LiteralPath $Folder)) { throw "Cannot open the label folder $Folder - check the network / shared folder." }
$doneDir = Join-Path $Folder "printed"; $badDir = Join-Path $Folder "failed"
foreach ($d in @($doneDir, $badDir)) { if (-not (Test-Path -LiteralPath $d)) { [void](New-Item -ItemType Directory -Path $d) } }
Write-Host "Watching" $Folder "- leave this window open. Stop with Ctrl+C."
while ($true) {
  try {
    $jobs = @(Get-ChildItem -LiteralPath $Folder | Where-Object { -not $_.PSIsContainer -and $_.Name -match '^[0-9-]+\.fjb$' } | Sort-Object Name)
    foreach ($j in $jobs) {
      try {
        PrintOne $j.FullName
        Move-Item -LiteralPath $j.FullName -Destination (Join-Path $doneDir $j.Name) -Force
        Write-Host (Get-Date -Format "HH:mm:ss") "printed" $j.Name
      } catch {
        Write-Host (Get-Date -Format "HH:mm:ss") "FAILED" $j.Name ":" $_.Exception.Message -ForegroundColor Red
        [Console]::Beep(800, 400)
        Move-Item -LiteralPath $j.FullName -Destination (Join-Path $badDir $j.Name) -Force
      }
    }
  } catch {
    Write-Host (Get-Date -Format "HH:mm:ss") "folder not reachable, retrying:" $_.Exception.Message -ForegroundColor Yellow
    Start-Sleep -Seconds 10
  }
  Start-Sleep -Seconds 2
}
