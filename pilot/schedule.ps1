param([ValidateSet("install","status","disable")][string]$Action="status")
$ErrorActionPreference="Stop"
$name="Podrabotka-PrivateSearch"
$root=Split-Path -Parent $PSScriptRoot
$python=Join-Path $root ".venv\Scripts\pythonw.exe"
$script=Join-Path $PSScriptRoot "supervise.py"
$user=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
if ($Action -eq "install") {
    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
        throw "Task already exists"
    }
    $run=New-ScheduledTaskAction -Execute $python -Argument ('-B "'+$script+'"') -WorkingDirectory $root
    $logon=New-ScheduledTaskTrigger -AtLogOn -User $user
    $timer=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5)
    $who=New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $config=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName $name -Action $run -Trigger @($logon,$timer) -Principal $who -Settings $config | Out-Null
}
if ($Action -eq "disable") {
    Disable-ScheduledTask -TaskName $name | Out-Null
}
Get-ScheduledTask -TaskName $name | Select-Object TaskName,State
