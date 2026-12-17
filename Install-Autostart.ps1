param([switch]$Remove,[switch]$ManagementOnly)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$task = 'Skyski-MSN-Bridge'
$existing = Get-ScheduledTask -TaskName $task -TaskPath '\' -ErrorAction SilentlyContinue
$launcher = Join-Path $root 'Start-Background.cmd'
$arguments = '/d /s /c ""' + $launcher + '"'
if ($ManagementOnly) { $arguments += ' --management-only' }
$arguments += '"'
$cmd = Join-Path $env:SystemRoot 'System32\cmd.exe'
if ($existing) {
    $actions = @($existing.Actions)
    if ($actions.Count -ne 1 -or $actions[0].Execute -ne $cmd -or $actions[0].WorkingDirectory -ne $root -or $actions[0].Arguments -notin @(
        ('/d /s /c ""' + $launcher + '""'),
        ('/d /s /c ""' + $launcher + '" --management-only"'))) {
        throw 'Existing task does not match this installation; refusing to modify it.'
    }
}
if ($Remove) {
    if ($existing) { Unregister-ScheduledTask -TaskName $task -TaskPath '\' -Confirm:$false }
    return
}
if ($existing) { throw 'Task already exists. Remove it explicitly before changing options.' }
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $cmd -Argument $arguments -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $task -TaskPath '\' -Action $action -Trigger $trigger -Principal $principal | Out-Null
