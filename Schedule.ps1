param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$name = 'SugarResearchScout-Arxiv'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$scriptFile = Join-Path $PSScriptRoot 'app.py'
$task = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($Remove) {
    if ($task -and $task.Actions.Arguments -eq ('"' + $scriptFile + '" --tick')) {
        Unregister-ScheduledTask -TaskName $name -TaskPath '\' -Confirm
    } else { throw 'No matching task for this installation.' }
    exit
}
if (Get-ScheduledTask -TaskName 'ResearchAgent-Arxiv' -TaskPath '\' -ErrorAction SilentlyContinue) {
    throw 'Remove ResearchAgent-Arxiv from the old installation before registering this task.'
}
if ($task) { throw 'Task already exists. Remove the previous schedule first.' }
$code = 'import sys;print(sys.executable)'
if (Get-Command uv.exe -ErrorAction SilentlyContinue) {
    $exe = uv.exe run --directory $PSScriptRoot --locked python -c $code
    if ($LASTEXITCODE -ne 0) { throw 'uv failed to prepare Python.' }
}
elseif (Get-Command py -ErrorAction SilentlyContinue) { $exe = py -3 -c $code }
else { $exe = python -c $code }
if (!$exe -or !(Test-Path -LiteralPath $exe)) { throw 'Python 3 not found.' }
$windowless = Join-Path (Split-Path $exe) 'pythonw.exe'
if (Test-Path -LiteralPath $windowless) { $exe = $windowless }
$action = New-ScheduledTaskAction -Execute $exe -Argument ('"' + $scriptFile + '" --tick') -WorkingDirectory $PSScriptRoot
$login = New-ScheduledTaskTrigger -AtLogOn -User $user
$login.Delay = 'PT5M'
$hour = New-ScheduledTaskTrigger -Once -At (Get-Date).AddHours(1) -RepetitionInterval (New-TimeSpan -Hours 1)
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$options = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 45)
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($login,$hour) -Principal $principal -Settings $options
