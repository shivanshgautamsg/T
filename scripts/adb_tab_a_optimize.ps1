<#
.SYNOPSIS
    Disables Android 12+ PhantomProcessKiller on Galaxy Tab A via ADB so Termux stays alive 24/7.
#>
Write-Host "Checking connected ADB devices..." -ForegroundColor Cyan
adb devices

Write-Host "Disabling Android PhantomProcessKiller limit..." -ForegroundColor Cyan
adb shell "/system/bin/device_config set_sync_disabled_for_tests persistent; /system/bin/device_config put activity_manager max_phantom_processes 2147483647"

Write-Host "Verifying setting (expected: 2147483647):" -ForegroundColor Cyan
adb shell "dumpsys activity settings | grep max_phantom_processes"
