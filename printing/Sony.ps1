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

function PrintOne($path) {
  $bits = [IO.File]::ReadAllBytes($path)
  if ($bits.Length -ne 19200) { throw "Not a label file: $path" }
  # 480 x 320 dots, 1 bit per pixel, top-down BMP header + black/white palette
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
    $doc.DefaultPageSettings.Landscape = $false
    $doc.DefaultPageSettings.Margins = New-Object Drawing.Printing.Margins(0, 0, 0, 0)
    $doc.DefaultPageSettings.PaperSize = New-Object Drawing.Printing.PaperSize("FJ60x40", 236, 157)
    $doc.add_PrintPage({
      param($s, $e)
      $g = $e.Graphics
      $g.PageUnit = [Drawing.GraphicsUnit]::Millimeter
      $g.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::NearestNeighbor
      $g.DrawImage($img, (New-Object Drawing.RectangleF(0, 0, 60, 40)))
      $e.HasMorePages = $false
    })
    $doc.Print()
  } finally { $doc.Dispose(); $img.Dispose(); $bw.Close(); $mem.Close() }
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
