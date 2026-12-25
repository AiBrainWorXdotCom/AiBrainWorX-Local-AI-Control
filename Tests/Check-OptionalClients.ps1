$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('aibrainworx-optional-client-test-' + [guid]::NewGuid().ToString('N'))
try {
    [void][IO.Directory]::CreateDirectory($testRoot)
    $workspace = Join-Path $testRoot 'workspace'
    [void][IO.Directory]::CreateDirectory($workspace)
    $python = (Get-Command python.exe -ErrorAction Stop).Source
    $config = Join-Path $testRoot 'config.local.json'
    # Shape written by Setup.ps1 Quick Start when the optional npm clients are
    # declined: Node and Harness are recorded as empty strings.
    $settings = @{NodeExecutable='';HarnessEntry='';PythonExecutable=$python;WorkspaceRoot=$workspace;StateRoot=$testRoot;ModelBackend='compatible';ModelBaseUrl='http://127.0.0.1:8080/v1';ModelId='configure-in-webui';ModelLabel='Configure in Web UI';GatewayPort=18082;HarnessPort=13080}
    [IO.File]::WriteAllText($config,($settings | ConvertTo-Json))

    . (Join-Path $root 'app\Settings.ps1')
    $loaded = Read-AwxSettings $config
    if ($loaded.HarnessEntry -cne '' -or $loaded.NodeExecutable -cne '') { throw 'Optional client settings were not preserved as empty.' }

    $status = (& (Join-Path $root 'app\Launcher.ps1') -Action Status -ConfigPath $config) -join "`n"
    if ($status -notmatch 'Not installed - rerun Setup\.cmd') { throw 'Launcher did not report the optional Harness client as not installed.' }

    $settings.HarnessEntry = 'relative\client.js'
    [IO.File]::WriteAllText($config,($settings | ConvertTo-Json))
    $rejected = $false
    try { Read-AwxSettings $config | Out-Null } catch { $rejected = $true }
    if (-not $rejected) { throw 'A relative optional client path was accepted.' }

    $settings.HarnessEntry = ''
    $settings.PythonExecutable = ''
    [IO.File]::WriteAllText($config,($settings | ConvertTo-Json))
    $rejected = $false
    try { Read-AwxSettings $config | Out-Null } catch { $rejected = $true }
    if (-not $rejected) { throw 'A missing required Python setting was accepted.' }

    Write-Output 'Optional client checks passed: Python-only Quick Start settings load, launcher status reports Harness as not installed, and invalid or missing required paths are still rejected.'
} finally {
    if (Test-Path -LiteralPath $testRoot) {
        $resolved = (Resolve-Path -LiteralPath $testRoot).Path
        $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
        if (-not $resolved.StartsWith($tempRoot,[StringComparison]::OrdinalIgnoreCase) -or -not ([IO.Path]::GetFileName($resolved)).StartsWith('aibrainworx-optional-client-test-')) { throw 'Refusing cleanup outside the temporary test folder.' }
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
$global:LASTEXITCODE = 0
