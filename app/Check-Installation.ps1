$ErrorActionPreference='Stop'
try {
    . (Join-Path $PSScriptRoot 'Settings.ps1')
    $settings=Read-AwxSettings (Join-Path (Split-Path $PSScriptRoot -Parent) 'config.local.json')
    if(-not (Test-Path -LiteralPath $settings.PythonExecutable -PathType Leaf)){throw 'Setup required'}
    # Optional npm clients are skipped on Quick Start installs; only verify the
    # paths setup recorded, otherwise Launch.cmd would loop back into Setup.
    foreach($field in @('NodeExecutable','HarnessEntry')) {
        $value=[string]$settings.$field
        if($value -and -not (Test-Path -LiteralPath $value -PathType Leaf)){throw 'Setup required'}
    }
    if(-not (Test-Path -LiteralPath $settings.WorkspaceRoot -PathType Container)){throw 'Setup required'}
    exit 0
} catch {
    Write-Output 'This portable launcher needs setup for this PC. Run Setup.cmd to select its installed tools and model.'
    exit 2
}
