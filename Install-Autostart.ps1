param(
    [switch]$Remove,
    [switch]$ManagementOnly,
    [string]$PythonExe,
    [string]$CredentialsFile
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$task = 'Skyski-MSN-Bridge'
$marker = 'Skyski MSN Bridge native scheduled runtime v2'
$existing = Get-ScheduledTask -TaskName $task -TaskPath '\' -ErrorAction SilentlyContinue
$script = Join-Path $root 'native_background.py'
$launcher = Join-Path $root 'Start-Background.cmd'
$cmd = Join-Path $env:SystemRoot 'System32\cmd.exe'
$prefix = '-u "' + $script + '" scheduled --config "' + (Join-Path $root 'config.json') + '"'
if ($existing) {
    $actions = @($existing.Actions)
    $isOwned = $false
    if ($actions.Count -eq 1 -and $actions[0].WorkingDirectory -eq $root) {
        if ($existing.Description -eq $marker -and $actions[0].Arguments.StartsWith($prefix,[StringComparison]::Ordinal)) {
            $isOwned = $true
        }
        elseif ($actions[0].Execute -eq $cmd -and $actions[0].Arguments -in @(
            ('/d /s /c ""' + $launcher + '""'),
            ('/d /s /c ""' + $launcher + '" --management-only"'))) {
            $isOwned = $true
        }
    }
    if (-not $isOwned) { throw 'Existing task does not match this installation; refusing to modify it.' }
}
if ($Remove) {
    if ($existing) {
        if ($existing.State -eq 'Running') { throw 'Stop the background service before unregistering its task.' }
        Unregister-ScheduledTask -TaskName $task -TaskPath '\' -Confirm:$false
    }
    return
}
if ($existing) { throw 'Task already exists. Remove it explicitly before changing options.' }
if (-not $PythonExe) {
    $PythonExe = & py -3 -c "import sys; print(sys.executable)"
    if ($LASTEXITCODE -ne 0) { throw 'Python launcher unavailable.' }
}
$PythonExe = (Resolve-Path -LiteralPath $PythonExe).Path
if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) { throw 'Python executable not found.' }
& $PythonExe -c "import sys; raise SystemExit(sys.version_info < (3,11))"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 or later required.' }
$arguments = $prefix
if ($ManagementOnly) { $arguments += ' --management-only' }
if ($CredentialsFile) {
    $file = (Resolve-Path -LiteralPath $CredentialsFile).Path
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw 'Private credentials file not found.' }
    $arguments += ' --credentials-file "' + $file + '"'
}
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $PythonExe -Argument $arguments -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $task -TaskPath '\' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description $marker | Out-Null
