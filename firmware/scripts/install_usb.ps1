param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern("^[A-Za-z]$")]
    [string]$DriveLetter
)

$ErrorActionPreference = "Stop"
$drive = "$($DriveLetter.ToUpper()):"
if (-not (Test-Path "$drive\")) {
    throw "Drive $drive not found. Plug in a FAT32 USB drive and pass its letter, e.g. -DriveLetter E"
}

Push-Location "$PSScriptRoot\.."
try {
    & "$PSScriptRoot\build.ps1"
    $targetDir = "$drive\EFI\BOOT"
    New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
    Copy-Item "efi_disk\EFI\BOOT\BOOTX64.EFI" "$targetDir\BOOTX64.EFI" -Force
    Write-Host "[OK] Installed KeevGO Bare-Metal Firmware to $targetDir\BOOTX64.EFI"
    Write-Host "[INFO] Boot any x86_64 UEFI PC/laptop (Dell, HP, Lenovo, Intel Mac) via Boot Menu (F12/F9/Option)."
} finally {
    Pop-Location
}
