# Refresh Frontend/public/dk-data from a running Genus_dk (Installer Pulse) server.
#
#   1. Start Genus_dk:   node <Genus_dk>\installer-pulse\server.js        (serves http://localhost:3000)
#   2. Run this script from the Frontend folder:
#        .\scripts\dk-export\refresh.ps1 -DkDir C:\Users\<you>\Downloads\Genus_dk\installer-pulse
#
# It signs in to Genus_dk with its own demo logins (md and admin, the demo password from DK's lib/auth.js,
# or DK_PW if you set it), saves every page's JSON answer to a temporary folder, then copies the files the
# DK modules use into public/dk-data (minified).
param(
  [Parameter(Mandatory = $true)][string]$DkDir,
  [string]$Base = 'http://localhost:3000'
)
$ErrorActionPreference = 'Stop'
$node = "$env:ProgramFiles\nodejs\node.exe"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$tmp = Join-Path $env:TEMP 'dk-data-export'
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
if (-not $env:DK_PW) {
  $env:DK_PW = (Select-String -Path (Join-Path $DkDir 'lib\auth.js') -Pattern 'const DEFAULT_PASSWORD = "([^"]+)"').Matches[0].Groups[1].Value
}
& $node (Join-Path $here 'dk-export.cjs') $DkDir $tmp $Base
& $node (Join-Path $here 'dk-export-views.cjs') $tmp $Base
& $node (Join-Path $here 'dk-export-params.cjs') $tmp $Base
& $node (Join-Path $here 'dk-plan.cjs') $tmp $Base
& $node (Join-Path $here 'dk-copy.cjs') $tmp (Join-Path (Split-Path -Parent (Split-Path -Parent $here)) 'public\dk-data')
