//! Target Architecture & Cross-Platform Portability Descriptor
pub const fn target_arch_name() -> &'static str {
    if cfg!(target_arch = "x86_64") {
        "x86_64-uefi"
    } else if cfg!(target_arch = "aarch64") {
        "aarch64-uefi"
    } else if cfg!(target_arch = "riscv64") {
        "riscv64-uefi"
    } else {
        "unknown-uefi"
    }
}
