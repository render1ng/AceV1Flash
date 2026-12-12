# Prepare the same environment used by the desktop. No Python is needed to run this script.
[CmdletBinding()]
param([switch]$Json)
$ErrorActionPreference = "Stop"
$program = if ($env:ACEMUSIC_BIN) { $env:ACEMUSIC_BIN } else { "acemusic" }
$arguments = @("setup")
if ($Json) { $arguments += "--json" }
& $program @arguments
exit $LASTEXITCODE
