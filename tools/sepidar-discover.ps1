# Faraz Jam - Sepidar structure report (READ-ONLY).
# Lists SQL Server instances, databases, tables, columns and row counts.
# It reads NO business rows and changes NOTHING. Output: sepidar-structure.txt next to this script.
# Run on the Sepidar server with: sepidar-discover.bat (or: powershell -ExecutionPolicy Bypass -File sepidar-discover.ps1)

param(
  [string]$Server = "",     # e.g. 192.168.1.150 or 192.168.1.150\SEPIDAR ; empty = this computer
  [string]$User = "",       # SQL login (empty = Windows login)
  [string]$Password = ""
)
$ErrorActionPreference = "Continue"
$out = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "sepidar-structure.txt"
$lines = New-Object System.Collections.ArrayList
function W($t) { [void]$lines.Add([string]$t); Write-Host $t }

W ("Faraz Jam Sepidar structure report - " + (Get-Date -Format "yyyy-MM-dd HH:mm") + " - computer " + $env:COMPUTERNAME)
W ""

# 1. Instances from the registry (only when run on the server itself)
$instances = @()
if (-not $Server) {
$reg = "HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\Instance Names\SQL"
try {
  $props = Get-ItemProperty $reg -ErrorAction Stop
  foreach ($p in $props.PSObject.Properties) {
    if ($p.Name -like "PS*") { continue }
    $instances += $p.Name
    W ("Instance: " + $p.Name + "  (id " + $p.Value + ")")
    $base = "HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\" + $p.Value + "\MSSQLServer"
    try { $tcp = Get-ItemProperty ($base + "\SuperSocketNetLib\Tcp") -ErrorAction Stop; W ("  TCP enabled: " + $tcp.Enabled) } catch { W "  TCP enabled: ?" }
    try { $ip = Get-ItemProperty ($base + "\SuperSocketNetLib\Tcp\IPAll") -ErrorAction Stop; W ("  TCP port: '" + $ip.TcpPort + "'  dynamic: '" + $ip.TcpDynamicPorts + "'") } catch { }
    try { $lm = Get-ItemProperty $base -ErrorAction Stop; W ("  LoginMode: " + $lm.LoginMode + "  (1 = Windows only, 2 = Windows + SQL logins)") } catch { }
  }
} catch { W "No SQL Server instances found in the registry (try running as Administrator)." }
try { $b = Get-Service SQLBrowser -ErrorAction Stop; W ("SQL Browser service: " + $b.Status) } catch { W "SQL Browser service: not found" }
}
W ""

function Q($server, $db, $sql) {
  if ($script:User) { $auth = "User ID=" + $script:User + ";Password=" + $script:Password } else { $auth = "Integrated Security=SSPI" }
  $cn = New-Object System.Data.SqlClient.SqlConnection("Server=$server;Database=$db;$auth;Connect Timeout=10;Application Name=FarazJam-ReadOnly-Discovery")
  $cn.Open()
  try {
    $cmd = $cn.CreateCommand(); $cmd.CommandTimeout = 60
    $cmd.CommandText = "SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED; " + $sql
    $da = New-Object System.Data.SqlClient.SqlDataAdapter($cmd)
    $t = New-Object System.Data.DataTable
    [void]$da.Fill($t)
    return ,$t
  } finally { $cn.Close() }
}

$targets = @()
if ($Server) { $targets += $Server } else {
  foreach ($inst in $instances) { if ($inst -eq "MSSQLSERVER") { $targets += "localhost" } else { $targets += ("localhost\" + $inst) } }
}
foreach ($server in $targets) {
  W ("===== Server " + $server + " =====")
  try {
    $v = Q $server "master" "SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(50)) AS v, CAST(SERVERPROPERTY('Edition') AS nvarchar(100)) AS e"
    W ("Version: " + $v.Rows[0].v + "  " + $v.Rows[0].e)
    $dbs = Q $server "master" "SELECT name FROM sys.databases WHERE database_id > 4 AND state = 0 ORDER BY name"
  } catch { W ("Cannot connect: " + $_.Exception.Message); continue }
  foreach ($d in $dbs.Rows) {
    $db = $d.name
    W ""
    W ("----- Database: " + $db + " -----")
    try {
      $tables = Q $server $db "SELECT s.name AS sch, t.name AS tbl, SUM(CASE WHEN p.index_id IN (0,1) THEN p.rows ELSE 0 END) AS n FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id JOIN sys.partitions p ON p.object_id = t.object_id GROUP BY s.name, t.name ORDER BY s.name, t.name"
      $cols = Q $server $db "SELECT s.name AS sch, t.name AS tbl, c.name AS col, ty.name AS typ, c.max_length AS len FROM sys.columns c JOIN sys.tables t ON t.object_id = c.object_id JOIN sys.schemas s ON s.schema_id = t.schema_id JOIN sys.types ty ON ty.user_type_id = c.user_type_id ORDER BY s.name, t.name, c.column_id"
      W ("Tables: " + $tables.Rows.Count)
      foreach ($t in $tables.Rows) {
        $names = @()
        foreach ($c in $cols.Rows) { if ($c.sch -eq $t.sch -and $c.tbl -eq $t.tbl) { $names += ($c.col + ":" + $c.typ) } }
        W ("[" + $t.sch + "].[" + $t.tbl + "]  rows=" + $t.n)
        W ("    " + ($names -join ", "))
      }
    } catch { W ("  error: " + $_.Exception.Message) }
  }
}

[System.IO.File]::WriteAllLines($out, [string[]]$lines.ToArray(), (New-Object System.Text.UTF8Encoding($true)))
Write-Host ""
Write-Host ("Saved: " + $out)
