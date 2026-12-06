$ErrorActionPreference = "Stop"
$qemu = "C:\Program Files\qemu\qemu-system-x86_64.exe"
$qemuImg = "C:\Program Files\qemu\qemu-img.exe"
$ovmf = "C:\Program Files\qemu\share\edk2-x86_64-code.fd"

if (-not (Test-Path $qemu)) { throw "QEMU not found at $qemu" }
if (-not (Test-Path $ovmf)) { throw "OVMF firmware not found at $ovmf" }

Push-Location "$PSScriptRoot\.."
try {
    if (-not (Test-Path "efi_disk\EFI\BOOT\BOOTX64.EFI")) {
        & "$PSScriptRoot\build.ps1"
    }
    if (-not (Test-Path "ovmf_code.fd")) {
        Copy-Item $ovmf "ovmf_code.fd" -Force
    }
    if (-not (Test-Path "node_disk.img")) {
        & $qemuImg create -f raw node_disk.img 256M | Out-Null
    }

    Write-Host "[QEMU] Booting KeevGO Bare-Metal Firmware with OVMF (4 cores, 1GB RAM, e1000e NIC, NVMe)..."
    & $qemu `
        -machine q35 -cpu max -smp 4 -m 1024 `
        -drive if=pflash,format=raw,readonly=on,file=ovmf_code.fd `
        -drive format=raw,file=fat:rw:.\efi_disk `
        -drive file=node_disk.img,if=none,id=nvm `
        -device nvme,serial=KEEVGO01,drive=nvm `
        -netdev user,id=net0 -device e1000e,netdev=net0 `
        -nographic -serial mon:stdio
} finally {
    Pop-Location
}
