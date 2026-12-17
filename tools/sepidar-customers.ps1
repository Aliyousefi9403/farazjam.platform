# Faraz Jam - export Sepidar customers to CSV (READ-ONLY: only SELECT, changes nothing in Sepidar).
# Output: sepidar-customers-<database>.csv next to this script, for Settings -> "ورود مشتری‌ها از سپیدار".
# On the Sepidar server:   sepidar-customers.bat   (Windows login, no password needed)
# From another PC:         -Server 192.168.1.150\SEPIDAR -User <read-only login> -Password <...>
param(
  [string]$Server = "localhost\SEPIDAR",
  [string]$User = "",
  [string]$Password = "",
  [string[]]$Databases = @("Sepidar01", "Sepidar02")
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($User) { $auth = "User ID=" + $User + ";Password=" + $Password } else { $auth = "Integrated Security=SSPI" }

$sql = @"
SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED;
SELECT dl.Code AS code,
       LTRIM(RTRIM(ISNULL(p.Name, N'') + N' ' + ISNULL(p.LastName, N''))) AS name,
       (SELECT TOP 1 a.Address FROM GNR.PartyAddress a WHERE a.PartyRef = p.PartyId ORDER BY a.IsMain DESC) AS address,
       (SELECT TOP 1 ph.Phone FROM GNR.PartyPhone ph WHERE ph.PartyRef = p.PartyId ORDER BY ph.IsMain DESC) AS phone,
       inv.n AS invoices, inv.last AS last_invoice
FROM GNR.Party p
LEFT JOIN ACC.DL dl ON dl.DLId = p.DLRef
LEFT JOIN (SELECT CustomerPartyRef, COUNT(*) AS n, MAX([Date]) AS last FROM SLS.Invoice GROUP BY CustomerPartyRef) inv
       ON inv.CustomerPartyRef = p.PartyId
WHERE p.IsCustomer = 1
ORDER BY inv.last DESC
"@

function Cell($v) {
  if ($v -eq $null -or $v -is [DBNull]) { return '""' }
  return '"' + ([string]$v).Replace('"', '""').Replace("`r", " ").Replace("`n", " ") + '"'
}

foreach ($db in $Databases) {
  Write-Host ""
  Write-Host "===== $Server / $db ====="
  try {
    $cn = New-Object System.Data.SqlClient.SqlConnection("Server=$Server;Database=$db;$auth;Connect Timeout=15;Application Name=FarazJam-ReadOnly-Customers")
    $cn.Open()
    try {
      $cmd = $cn.CreateCommand(); $cmd.CommandTimeout = 120; $cmd.CommandText = $sql
      $t = New-Object System.Data.DataTable
      [void](New-Object System.Data.SqlClient.SqlDataAdapter($cmd)).Fill($t)
    } finally { $cn.Close() }
  } catch { Write-Host ("Cannot read: " + $_.Exception.Message) -ForegroundColor Red; continue }
  $out = Join-Path $here ("sepidar-customers-" + $db + ".csv")
  $sb = New-Object System.Text.StringBuilder
  [void]$sb.AppendLine('"کد","نام","تلفن","آدرس","تعداد فاکتور","آخرین فاکتور"')
  foreach ($r in $t.Rows) {
    $last = ""; if (-not ($r.last_invoice -is [DBNull])) { $last = ([datetime]$r.last_invoice).ToString("yyyy-MM-dd") }
    [void]$sb.AppendLine(((Cell $r.code), (Cell $r.name), (Cell $r.phone), (Cell $r.address), (Cell $r.invoices), (Cell $last)) -join ",")
  }
  [IO.File]::WriteAllText($out, $sb.ToString(), (New-Object System.Text.UTF8Encoding($true)))
  Write-Host ("Customers: " + $t.Rows.Count + "  ->  " + $out)
  $i = 0
  foreach ($r in $t.Rows) { if ($i -ge 5) { break }; Write-Host ("   " + $r.name); $i++ }
}
Write-Host ""
Write-Host "Done. Nothing was changed in Sepidar."
