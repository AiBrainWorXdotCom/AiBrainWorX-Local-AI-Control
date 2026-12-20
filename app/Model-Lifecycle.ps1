# Shared process controls and state presentation. No work runs merely by importing.
function Get-CoderProcess {
    $serverPattern='(?:"|\s|^)'+[regex]::Escape($Server.Replace('/','\'))+'(?:"|\s|$)'
    $configPattern='(?:"|\s|^)'+[regex]::Escape($Config.Replace('/','\'))+'(?:"|\s|$)'
    @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object {
        if (-not $_.CommandLine) { return $false }
        $command=$_.CommandLine.Replace('/','\')
        ($command -match $serverPattern) -and
        ($command -match $configPattern) -and
        ($command -match ('--port\s+'+[regex]::Escape([string]$Port)+'(?:\s|$)'))
    })
}

function Test-PortBusy {
    $client=New-Object Net.Sockets.TcpClient
    try {
        $pending=$client.BeginConnect('127.0.0.1',$Port,$null,$null)
        if(-not $pending.AsyncWaitHandle.WaitOne(200)){return $false}
        $client.EndConnect($pending);return $true
    } catch { return $false } finally { $client.Dispose() }
}

function Get-CoderSnapshot {
    $owned=@(Get-CoderProcess);$health=$null
    try{$health=Invoke-RestMethod "$BaseUrl/health" -TimeoutSec 2}catch{}
    $ready=$health -and $health.service -eq 'strata' -and $health.loaded -and $health.model -in $ModelIds
    $phase='stopped';$detail='Model is stopped. Click Start model to load it.'
    $canStart=$false;$canStop=$owned.Count -gt 0
    if($ready){$phase='running';$detail=if($canStop){'Model is running and ready. Stop model releases its memory.'}else{'Model is ready in another controller. Stop it in its owning app.'}}
    elseif($health -and $health.service -eq 'strata' -and $health.loaded){$phase='conflict';$detail='A different Strata model is running. Select its profile to stop it first.'}
    elseif($owned.Count){$phase='starting';$detail='Model process is running. Waiting for its API; the first load can take several minutes.'}
    elseif(Test-PortBusy){$phase='conflict';$detail='Port 8081 is occupied. No second model will be started.'}
    else{$canStart=$true}
    [pscustomobject]@{backend='strata';modelId=$profileState.active.model.modelId;state=$phase;ready=[bool]$ready;canStart=$canStart;canStop=$canStop;detail=$detail}
}

function Invoke-AwxTreeKill([int]$ProcessId) {
    # Capture native stderr rather than turning a harmless exiting-child message
    # into a PowerShell terminating error before the final state can be checked.
    $info=New-Object Diagnostics.ProcessStartInfo
    $info.FileName=Join-Path $env:SystemRoot 'System32\taskkill.exe'
    $info.Arguments='/PID {0} /T /F' -f $ProcessId
    $info.UseShellExecute=$false;$info.CreateNoWindow=$true
    $info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
    $p=New-Object Diagnostics.Process;$p.StartInfo=$info
    try{[void]$p.Start();$stdout=$p.StandardOutput.ReadToEndAsync();$stderr=$p.StandardError.ReadToEndAsync();if(-not $p.WaitForExit(5000)){$p.Kill();throw 'The stop command timed out.'};return $p.ExitCode}finally{$p.Dispose()}
}

function Stop-AwxOwnedTree($Roots) {
    $snapshot=@(Get-CimInstance Win32_Process)
    $verifiedRoots=@($Roots | Where-Object {$root=$_;@($snapshot | Where-Object {$_.ProcessId -eq $root.ProcessId -and $_.CreationDate -eq $root.CreationDate}).Count})
    if(-not $verifiedRoots.Count){return}
    $owned=@{};foreach($root in $verifiedRoots){$owned[[int]$root.ProcessId]=$root}
    do {
        $added=$false
        foreach($p in $snapshot){if(-not $owned.ContainsKey([int]$p.ProcessId) -and $owned.ContainsKey([int]$p.ParentProcessId) -and $p.CreationDate -ge $owned[[int]$p.ParentProcessId].CreationDate){$owned[[int]$p.ProcessId]=$p;$added=$true}}
    } while($added)
    foreach($root in $verifiedRoots){
        $same=@(Get-CimInstance Win32_Process -Filter ('ProcessId = '+$root.ProcessId) | Where-Object {$_.CreationDate -eq $root.CreationDate})
        if($same.Count){[void](Invoke-AwxTreeKill ([int]$root.ProcessId))}
    }
    # Recheck the entire captured tree. An exited child is success, even if
    # taskkill reported it during the race. PID reuse never authorizes a kill.
    $remaining=@()
    for($attempt=0;$attempt -lt 8;$attempt++){
        $remaining=@(Get-CimInstance Win32_Process | Where-Object {$owned.ContainsKey([int]$_.ProcessId) -and $_.CreationDate -eq $owned[[int]$_.ProcessId].CreationDate})
        if(-not $remaining.Count){return}
        if($attempt -eq 0){foreach($p in $remaining){$fresh=@(Get-CimInstance Win32_Process -Filter ('ProcessId = '+$p.ProcessId) | Where-Object {$_.CreationDate -eq $p.CreationDate});if($fresh.Count){[void](Invoke-AwxTreeKill ([int]$p.ProcessId))}}}
        Start-Sleep -Milliseconds 200
    }
    throw ('Stop incomplete: {0} model process(es) are still running. Open Diagnostics before retrying.' -f $remaining.Count)
}

function Start-Coder {
    $lock=New-Object Threading.Mutex($false,'Local\StrataCoderManualStart8081');$held=$false
    try {
        $held=$lock.WaitOne(0);if(-not $held){throw 'Another model operation is in progress.'}
        if(@(Get-CoderProcess).Count){return 'Model is already starting or running.'}
        if(Test-PortBusy){throw 'Port 8081 is occupied. No second model was started.'}
        foreach($file in @($Python,$Server,$Config)){if(-not (Test-Path -LiteralPath $file -PathType Leaf)){throw "Missing installed component: $file"}}
        if(Get-Command Start-AwxDetachedProcess -ErrorAction SilentlyContinue){
            [void](Start-AwxDetachedProcess $Python $Python @('-u',$Server,'--engine','strata','--config',$Config,'--port',[string]$Port) $StrataRoot $Stdout $Stderr)
        }else{
            $arguments='-u "{0}" --engine strata --config "{1}" --port {2}' -f $Server,$Config,$Port
            $process=Start-Process -FilePath $Python -ArgumentList $arguments -WorkingDirectory $StrataRoot -WindowStyle Hidden -RedirectStandardOutput $Stdout -RedirectStandardError $Stderr -PassThru
        }
        return 'Starting model. Loading can take several minutes; the status turns green when ready.'
    } finally {if($held){$lock.ReleaseMutex()};$lock.Dispose()}
}

function Stop-Coder {
    $lock=New-Object Threading.Mutex($false,'Local\StrataCoderManualStart8081');$held=$false
    try {
        $held=$lock.WaitOne(0);if(-not $held){throw 'Another model operation is in progress.'}
        $processes=@(Get-CoderProcess)
        if(-not $processes.Count){return 'Model is already stopped.'}
        Stop-AwxOwnedTree $processes
        return 'Model stopped. Its engine processes have exited and memory is released.'
    } finally {if($held){$lock.ReleaseMutex()};$lock.Dispose()}
}

function Get-AwxModelPresentation($Snapshot,[bool]$Managed=$true) {
    $phase=if($Snapshot.state){$Snapshot.state}elseif($Snapshot.ready){'running'}else{'unavailable'}
    $styles=@{
        checking=@('CHECKING MODEL','#303642','#D1D7E0');stopped=@('STOPPED','#343A46','#E3E8EF')
        starting=@('STARTING - PLEASE WAIT','#59441F','#FFE0A1');stopping=@('STOPPING - PLEASE WAIT','#59441F','#FFE0A1')
        running=@('RUNNING - READY','#163F32','#BEFFCA');conflict=@('MODEL CONFLICT','#542E32','#FFD1D6')
        unavailable=@('SERVER OFFLINE','#542E32','#FFD1D6');error=@('ACTION FAILED','#542E32','#FFD1D6')
    }
    if(-not $styles.ContainsKey($phase)){$phase='error'}
    $s=$styles[$phase]
    [pscustomobject]@{state=$phase;label=$s[0];background=$s[1];foreground=$s[2];startEnabled=($Managed -and [bool]$Snapshot.canStart);stopEnabled=($Managed -and [bool]$Snapshot.canStop);busy=($phase -in @('starting','stopping'));detail=$Snapshot.detail}
}

function Test-AwxLoopbackPort([int]$TargetPort) {
    $client=New-Object Net.Sockets.TcpClient
    try {
        $pending=$client.BeginConnect('127.0.0.1',$TargetPort,$null,$null)
        if(-not $pending.AsyncWaitHandle.WaitOne(200)){return $false}
        $client.EndConnect($pending);return $true
    } catch { return $false } finally { $client.Dispose() }
}

function Format-AwxProcessArgs([string[]]$Arguments) {
    (@($Arguments) | ForEach-Object {
        $arg=[string]$_
        if($arg -match '[\s"]'){'"'+$arg.Replace('"','\"')+'"'}else{$arg}
    }) -join ' '
}

function Get-AwxManagedBackendProcess($Spec) {
    if(-not $Spec -or -not $Spec.port){return @()}
    $portPattern='--port\s+'+[regex]::Escape([string]$Spec.port)+'(?:\s|$)'
    if($Spec.backend -eq 'basalt'){
        $roots=@(Get-CimInstance Win32_Process -Filter "Name = 'basalt.exe'" | Where-Object {
            $_.CommandLine -and $_.CommandLine -match '(?:^|\s)serve(?:\s|$)' -and $_.CommandLine -match $portPattern
        })
        if($roots.Count){return $roots}
        return @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object {
            $_.CommandLine -and $_.CommandLine -match '-m\s+serve\.server' -and $_.CommandLine -match '--engine-bin' -and $_.CommandLine -match $portPattern
        })
    }
    $exeName=if($Spec.executable){[IO.Path]::GetFileName($Spec.executable.Replace('/','\'))}else{'llama-server.exe'}
    @(Get-CimInstance Win32_Process -Filter ("Name = '"+$exeName.Replace("'","''")+"'") | Where-Object {
        $_.CommandLine -and ($_.CommandLine -match $portPattern)
    })
}

function Get-AwxManagedBackendSnapshot($Spec) {
    $owned=@(Get-AwxManagedBackendProcess $Spec)
    $portBusy=Test-AwxLoopbackPort ([int]$Spec.port)
    $apiBase='http://127.0.0.1:'+[string]$Spec.port
    $models=$null;$loading=$false;$ready=$false
    if($portBusy){
        if($Spec.backend -eq 'llamacpp'){
            try{
                $req=[Net.HttpWebRequest]::Create($apiBase+'/health');$req.Timeout=1500
                try{$resp=$req.GetResponse();$resp.Close()}catch [Net.WebException]{if($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 503){$loading=$true}}
            }catch{}
        }
        try{$models=Invoke-RestMethod ($apiBase+'/v1/models') -TimeoutSec 2}catch{}
    }
    $entries=if($models -and $models.data){@($models.data)}else{@()}
    $matched=$entries | Where-Object { $_.id -eq $Spec.modelId } | Select-Object -First 1
    if($matched){
        if($Spec.backend -eq 'basalt' -and $matched.status -and $matched.status.value -eq 'loading'){ $loading=$true }
        else { $ready=$true }
    }
    $phase='stopped'
    $detail=if($Spec.managed){'Model is stopped. Click Start model to load it.'}else{'External connection. Configure executable and weights in Models to manage Start/Stop here.'}
    $canStart=$false;$canStop=$owned.Count -gt 0
    if($ready){
        $phase='running'
        $detail=if($canStop){($Spec.backend+' is running and ready. Stop model releases its GPU memory.')}else{($Spec.backend+' is ready in another process. Stop it in its owning window.')}
    }elseif($loading -or $owned.Count -gt 0){
        $phase='starting'
        $detail=if($Spec.backend -eq 'basalt'){'Basalt is loading weights into GPU memory. Wait until ready.'}else{'Local server is loading weights into memory.'}
    }elseif($entries.Count -gt 0){
        $phase='conflict'
        $detail=('A different model is loaded on port '+$Spec.port+'. Stop it before starting this profile.')
    }elseif($portBusy){
        $phase='conflict'
        $detail=('Port '+$Spec.port+' is occupied by another application. No second model will be started.')
    }else{
        $canStart=[bool]$Spec.managed
    }
    [pscustomobject]@{backend=$Spec.backend;modelId=$Spec.modelId;state=$phase;ready=[bool]$ready;canStart=$canStart;canStop=$canStop;managed=[bool]$Spec.managed;detail=$detail}
}

function Start-AwxManagedBackend($Spec,$Settings,[string]$ConfigPath) {
    if(-not $Spec.managed){throw 'Configure both the server executable and local weights file in Models before starting this backend.'}
    $lock=New-Object Threading.Mutex($false,('Local\AwxManagedModel'+$Spec.port));$held=$false
    try {
        $held=$lock.WaitOne(0);if(-not $held){throw 'Another model operation is in progress on this port.'}
        if(@(Get-AwxManagedBackendProcess $Spec).Count){return 'Model is already starting or running.'}
        if(Test-AwxLoopbackPort ([int]$Spec.port)){throw ('Port '+$Spec.port+' is occupied. No second model was started.')}
        foreach($file in @($Spec.executable,$Spec.modelPath)){if(-not (Test-Path -LiteralPath $file -PathType Leaf)){throw "Missing local file: $file"}}
        if($Settings -and $ConfigPath -and $Spec.dualGpu){
            $handoff=Invoke-AwxOperation $Settings $ConfigPath 'gpu-handoff' @{target='llm';freeIdle=$true}
            if(-not $handoff.allowed){throw $handoff.detail}
        }
        $logs=Join-Path $Settings.StateRoot 'logs'
        [void][IO.Directory]::CreateDirectory($logs)
        $stdout=Join-Path $logs ($Spec.backend+'-'+$Spec.port+'-stdout.log')
        $stderr=Join-Path $logs ($Spec.backend+'-'+$Spec.port+'-stderr.log')
        $workDir=if($Spec.cwd -and (Test-Path -LiteralPath $Spec.cwd -PathType Container)){$Spec.cwd}else{[IO.Path]::GetDirectoryName($Spec.executable)}
        if(Get-Command Start-AwxDetachedProcess -ErrorAction SilentlyContinue){
            [void](Start-AwxDetachedProcess $Settings.PythonExecutable $Spec.executable @($Spec.args) $workDir $stdout $stderr)
        }else{
            $argString=Format-AwxProcessArgs @($Spec.args)
            [void](Start-Process -FilePath $Spec.executable -ArgumentList $argString -WorkingDirectory $workDir -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru)
        }
        return ('Starting '+$Spec.backend+' on port '+$Spec.port+'. Loading can take a minute; the status turns green when ready.')
    } finally {if($held){$lock.ReleaseMutex()};$lock.Dispose()}
}

function Stop-AwxManagedBackend($Spec) {
    $lock=New-Object Threading.Mutex($false,('Local\AwxManagedModel'+$Spec.port));$held=$false
    try {
        $held=$lock.WaitOne(0);if(-not $held){throw 'Another model operation is in progress on this port.'}
        $processes=@(Get-AwxManagedBackendProcess $Spec)
        if(-not $processes.Count){return 'Model is already stopped.'}
        Stop-AwxOwnedTree $processes
        return ($Spec.backend+' stopped. Its engine processes have exited and GPU memory is released.')
    } finally {if($held){$lock.ReleaseMutex()};$lock.Dispose()}
}
