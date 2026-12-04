# Opens Windows Sandbox (a clean, throwaway Windows) with the built files of dist\ on its desktop, read-only, to try
# the installer or the portable zip as on a new PC. Everything done inside is lost when the sandbox is closed.
#
#     powershell -ExecutionPolicy Bypass -File packaging\sandbox.ps1 [-NoStart]
#
# Requires Windows 10/11 Pro or Enterprise with the "Windows Sandbox" feature turned on (once, then restart).
# Also writes dist\Ukiyomi-sandbox.wsb, which can be double-clicked afterwards.
param([switch]$NoStart)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root "dist"
if (-not (Test-Path (Join-Path $dist "*.zip"))) { throw "nothing built in dist\: run packaging\build.ps1 first" }

$inside = "C:\Users\WDAGUtilityAccount\Desktop\Ukiyomi-builds"
$wsb = Join-Path $dist "Ukiyomi-sandbox.wsb"
$xml = @"
<Configuration>
  <MappedFolders>
    <MappedFolder>
      <HostFolder>$([Security.SecurityElement]::Escape($dist))</HostFolder>
      <SandboxFolder>$inside</SandboxFolder>
      <ReadOnly>true</ReadOnly>
    </MappedFolder>
  </MappedFolders>
  <LogonCommand>
    <Command>explorer.exe $inside</Command>
  </LogonCommand>
</Configuration>
"@
[IO.File]::WriteAllText($wsb, $xml)
Write-Host "Written: $wsb"
if ($NoStart) { return }
try {
    Start-Process $wsb
} catch {
    Write-Host "Windows Sandbox did not start. Turn it on in 'Turn Windows features on or off' > Windows Sandbox,"
    Write-Host "restart Windows, then run this script again (or double-click $wsb)."
}
