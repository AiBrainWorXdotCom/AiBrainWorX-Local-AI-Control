function Get-LocalHardware {
    $cpu = 'CPU: see hardware check'
    $gpu = 'GPU: see hardware check'
    $ram = 'RAM: see hardware check'
    try {
        $cpu = ((Get-CimInstance Win32_Processor | Select-Object -First 1).Name -replace '\s+\d+-Core Processor','' -replace '\(R\)|\(TM\)','').Trim()
    } catch {}
    try {
        $memory = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory
        $ram = '{0} GB RAM' -f [math]::Round($memory/1GB)
    } catch {}
    $gpuCount = 0
    $gpus = @()
    try {
        $smi = Join-Path $env:SystemRoot 'System32\nvidia-smi.exe'
        if (-not (Test-Path -LiteralPath $smi)) { $smi = (Get-Command nvidia-smi.exe -ErrorAction Stop).Source }
        $lines = @(& $smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>$null | Where-Object { $_ -and $_.Trim() })
        if ($LASTEXITCODE -eq 0 -and $lines.Count -gt 0) {
            foreach ($line in $lines) {
                if ($line -match '^(.*),\s*(\d+)\s*$') {
                    $name = ($Matches[1] -replace '^NVIDIA GeForce\s+','').Trim()
                    $gb = [math]::Round(([double]$Matches[2])/1024)
                    $gpus += [pscustomobject]@{Name=$name;VramGb=$gb}
                }
            }
            $gpuCount = $gpus.Count
            if ($gpuCount -eq 1) {
                $gpu = '{0} / {1} GB VRAM' -f $gpus[0].Name,$gpus[0].VramGb
            } elseif ($gpuCount -gt 1) {
                $totalGb = ($gpus | Measure-Object -Property VramGb -Sum).Sum
                $uniqueNames = @($gpus | Select-Object -ExpandProperty Name -Unique)
                if ($uniqueNames.Count -eq 1) {
                    $gpu = '{0}x {1} / {2} GB VRAM' -f $gpuCount,$uniqueNames[0],$totalGb
                } elseif ($gpuCount -eq 2) {
                    $gpu = '{0} + {1} / {2} GB VRAM' -f $gpus[0].Name,$gpus[1].Name,$totalGb
                } else {
                    $gpu = '{0} GPUs / {1} GB VRAM' -f $gpuCount,$totalGb
                }
            }
        }
    } catch {
        try {
            $adapters = @(Get-CimInstance Win32_VideoController)
            $gpuCount = $adapters.Count
            if ($gpuCount -gt 0) { $gpu = $adapters[0].Name }
        } catch {}
    }
    return [pscustomobject]@{CPU=$cpu;GPU=$gpu;RAM=$ram;GpuCount=$gpuCount;Gpus=$gpus}
}
