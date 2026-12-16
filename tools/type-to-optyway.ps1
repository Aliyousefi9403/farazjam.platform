# Faraz Jam - type a cutting batch into Opty-Way from the office PC (no scanner needed).
# Runs on the OFFICE PC. Open the cutting PC in AnyDesk, click Opty-Way's first field (Quantity),
# and this script presses exactly the keys a USB scanner would (values + Tab/Enter).
# Nothing is installed on the cutting PC.
#
#   powershell -ExecutionPolicy Bypass -File type-to-optyway.ps1 -Test            (types one test row)
#   powershell -ExecutionPolicy Bypass -File type-to-optyway.ps1 -Batch 12 -Key fjk_...
param(
  [int]$Batch = 0,
  [string]$Key = "",
  [string]$Server = "http://localhost:8000",
  [switch]$Test,
  [int]$KeyDelayMs = 40,
  [int]$RowDelayMs = 600,
  [int]$StartDelaySec = 8,
  [switch]$DryRun
)
$ErrorActionPreference = "Stop"

function Escape-SendKeys([string]$s) {
  $out = New-Object System.Text.StringBuilder
  foreach ($ch in $s.ToCharArray()) {
    switch ($ch) {
      "`t" { [void]$out.Append("{TAB}") }
      "`r" { [void]$out.Append("{ENTER}") }
      "`n" { }
      { "+^%~(){}[]".Contains([string]$ch) } { [void]$out.Append("{" + $ch + "}") }
      default { [void]$out.Append($ch) }
    }
  }
  return $out.ToString()
}

function Split-Keys([string]$escaped) {
  # split into single SendKeys tokens: {TAB}, {ENTER}, {+}, or one character
  return [regex]::Matches($escaped, "\{[^}]+\}|\{\}\}|.") | ForEach-Object { $_.Value }
}

if ($Test) {
  $rows = @(@{ payload = "1250`t800`t1`tTEST-01`r"; text = "TEST 1250 x 800" })
} else {
  if ($Batch -le 0 -or -not $Key) { Write-Host "Use -Test, or give -Batch <number> and -Key <fjk_... key from Settings>"; exit 1 }
  $h = @{ Authorization = "Bearer " + $Key }
  $r = Invoke-RestMethod -Uri ($Server + "/api/cutting/batches/" + $Batch + "/optyway") -Headers $h
  $rows = @()
  foreach ($c in $r.codes) {
    $desc = ($c.rows | ForEach-Object { "" + $_.w + " x " + $_.h + " " + $_.label }) -join " | "
    $rows += @{ payload = $c.payload; text = $desc }
  }
  Write-Host ("Batch " + $r.batch_no + ": " + $r.thickness + "mm " + $r.glass_type + " - " + $rows.Count + " code(s)")
}

Write-Host ""
foreach ($x in $rows) { Write-Host ("  " + $x.text) }
Write-Host ""
if ($DryRun) {
  foreach ($x in $rows) { Write-Host ((Split-Keys (Escape-SendKeys $x.payload)) -join " ") }
  exit 0
}
Add-Type -AssemblyName System.Windows.Forms
Write-Host ("Now click Opty-Way's first field in the AnyDesk window. Typing starts in " + $StartDelaySec + " seconds...")
for ($i = $StartDelaySec; $i -gt 0; $i--) { Write-Host -NoNewline ("" + $i + " "); Start-Sleep -Seconds 1 }
Write-Host ""
$n = 0
foreach ($x in $rows) {
  $n++
  foreach ($k in (Split-Keys (Escape-SendKeys $x.payload))) {
    [System.Windows.Forms.SendKeys]::SendWait($k)
    Start-Sleep -Milliseconds $KeyDelayMs
  }
  Write-Host ("typed " + $n + "/" + $rows.Count + ": " + $x.text)
  Start-Sleep -Milliseconds $RowDelayMs
}
Write-Host "Done. Check the rows in Opty-Way against the paper slip."
