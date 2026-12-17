# Faraz Jam - export sales figures from Sepidar (READ-ONLY: only SELECT, changes nothing in Sepidar).
# Writes three CSV files per database into the shared folder; the platform imports them by itself
# (Settings -> "فروش از سپیدار") and shows them only to the managers.
#   sepidar-invoices-<db>.csv   number, date, customer code, customer, net amount (rial), state
#   sepidar-items-<db>.csv      number, date, item title, quantity, net amount (rial)
#   sepidar-parties-<db>.csv    customer code, customer, remaining balance (rial)
# On the Sepidar server:   sepidar-finance.bat   (Windows login, no password needed)
param(
  [string]$Server = "localhost\SEPIDAR",
  [string]$User = "",
  [string]$Password = "",
  [string[]]$Databases = @("Sepidar01", "Sepidar02"),
  [string]$Out = "\\192.168.1.150\Salon\FJ-Finance"
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($User) { $auth = "User ID=" + $User + ";Password=" + $Password } else { $auth = "Integrated Security=SSPI" }
try { if (-not (Test-Path -LiteralPath $Out)) { [void](New-Item -ItemType Directory -Path $Out) } }
catch { Write-Host ("Cannot use " + $Out + " - writing next to this script instead.") -ForegroundColor Yellow; $Out = $here }

$queries = @{
  "invoices" = @"
SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED;
SELECT i.Number AS number, i.[Date] AS d, dl.Code AS code,
       LTRIM(RTRIM(ISNULL(p.Name, N'') + N' ' + ISNULL(p.LastName, N''))) AS name,
       COALESCE(i.NetPriceInBaseCurrency, i.NetPrice, 0) AS net, i.State AS state
FROM SLS.Invoice i
LEFT JOIN GNR.Party p ON p.PartyId = i.CustomerPartyRef
LEFT JOIN ACC.DL dl ON dl.DLId = p.DLRef
"@
  "items" = @"
SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED;
SELECT i.Number AS number, i.[Date] AS d, ISNULL(it.Title, ii.Description) AS item,
       ii.Quantity AS qty, COALESCE(ii.NetPriceInBaseCurrency, ii.NetPrice, 0) AS net
FROM SLS.InvoiceItem ii
JOIN SLS.Invoice i ON i.InvoiceId = ii.InvoiceRef
LEFT JOIN INV.Item it ON it.ItemID = ii.ItemRef
"@
  "parties" = @"
SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED;
SELECT dl.Code AS code, LTRIM(RTRIM(ISNULL(p.Name, N'') + N' ' + ISNULL(p.LastName, N''))) AS name,
       ISNULL(p.CustomerRemaining, 0) AS remaining
FROM GNR.Party p
LEFT JOIN ACC.DL dl ON dl.DLId = p.DLRef
WHERE p.IsCustomer = 1
"@
}
$headers = @{
  "invoices" = '"number","date","code","name","net","state"'
  "items"    = '"number","date","item","qty","net"'
  "parties"  = '"code","name","remaining"'
}

function Cell($v) {
  if ($v -eq $null -or $v -is [DBNull]) { return '""' }
  if ($v -is [datetime]) { return '"' + $v.ToString("yyyy-MM-dd", [Globalization.CultureInfo]::InvariantCulture) + '"' }
  if ($v -is [decimal] -or $v -is [double]) { return '"' + $v.ToString([Globalization.CultureInfo]::InvariantCulture) + '"' }
  return '"' + ([string]$v).Replace('"', '""').Replace("`r", " ").Replace("`n", " ") + '"'
}

foreach ($db in $Databases) {
  Write-Host ""
  Write-Host "===== $Server / $db ====="
  try {
    $cn = New-Object System.Data.SqlClient.SqlConnection("Server=$Server;Database=$db;$auth;Connect Timeout=15;Application Name=FarazJam-ReadOnly-Finance")
    $cn.Open()
  } catch { Write-Host ("Cannot connect: " + $_.Exception.Message) -ForegroundColor Red; continue }
  try {
    foreach ($kind in @("invoices", "items", "parties")) {
      $cmd = $cn.CreateCommand(); $cmd.CommandTimeout = 300; $cmd.CommandText = $queries[$kind]
      $t = New-Object System.Data.DataTable
      [void](New-Object System.Data.SqlClient.SqlDataAdapter($cmd)).Fill($t)
      $sb = New-Object System.Text.StringBuilder
      [void]$sb.AppendLine($headers[$kind])
      foreach ($r in $t.Rows) {
        $cells = @(); foreach ($c in $t.Columns) { $cells += (Cell $r[$c.ColumnName]) }
        [void]$sb.AppendLine($cells -join ",")
      }
      $file = Join-Path $Out ("sepidar-" + $kind + "-" + $db + ".csv")
      $tmp = $file + ".tmp"
      [IO.File]::WriteAllText($tmp, $sb.ToString(), (New-Object System.Text.UTF8Encoding($true)))
      Move-Item -LiteralPath $tmp -Destination $file -Force
      Write-Host ("  " + $kind + ": " + $t.Rows.Count + " rows -> " + $file)
    }
  } catch { Write-Host ("Cannot read: " + $_.Exception.Message) -ForegroundColor Red }
  finally { $cn.Close() }
}
Write-Host ""
Write-Host "Done. Nothing was changed in Sepidar."
