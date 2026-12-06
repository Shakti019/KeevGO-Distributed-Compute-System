$ErrorActionPreference = "Stop"
$env:Path += ";$env:USERPROFILE\.cargo\bin"

Push-Location "$PSScriptRoot\.."
try {
    rustup target add x86_64-unknown-uefi | Out-Null
    cargo build --release --target x86_64-unknown-uefi
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    $efiSrc = "target\x86_64-unknown-uefi\release\keevgo_firmware.efi"
    $bootDir = "efi_disk\EFI\BOOT"
    New-Item -ItemType Directory -Force -Path $bootDir | Out-Null
    Copy-Item $efiSrc "$bootDir\BOOTX64.EFI" -Force

    $hash = (Get-FileHash "$bootDir\BOOTX64.EFI" -Algorithm SHA256).Hash.ToLower()
    Write-Host "[BUILD OK] BOOTX64.EFI -> $bootDir\BOOTX64.EFI (sha256: $hash)"
} finally {
    Pop-Location
}
