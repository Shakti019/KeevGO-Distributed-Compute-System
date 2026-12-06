use crate::hw::pci::{pci_read32, PciDeviceInfo};

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum GpuVendor {
    None,
    Nvidia,
    Amd,
    Intel,
    VirtIoOrQemu,
    Other,
}

pub struct GpuProbe {
    pub present: bool,
    pub vendor: GpuVendor,
    pub vendor_id: u16,
    pub device_id: u16,
    pub bar0_mmio: u64,
    pub pmc_boot_id: u32,
    pub compute_capable: bool,
}

pub fn vendor_label(v: GpuVendor) -> &'static str {
    match v {
        GpuVendor::None => "None",
        GpuVendor::Nvidia => "NVIDIA",
        GpuVendor::Amd => "AMD",
        GpuVendor::Intel => "Intel",
        GpuVendor::VirtIoOrQemu => "VirtIO/QEMU",
        GpuVendor::Other => "Other",
    }
}

/// Probes PCI Display/GPU controllers (class 0x03) and maps BAR0 MMIO aperture.
pub fn probe_gpu(devs: &[PciDeviceInfo]) -> GpuProbe {
    let mut out = GpuProbe {
        present: false,
        vendor: GpuVendor::None,
        vendor_id: 0,
        device_id: 0,
        bar0_mmio: 0,
        pmc_boot_id: 0,
        compute_capable: false,
    };

    for d in devs {
        if d.class_code == 0x03 {
            out.present = true;
            out.vendor_id = d.vendor_id;
            out.device_id = d.device_id;
            out.vendor = match d.vendor_id {
                0x10DE => GpuVendor::Nvidia,
                0x1002 => GpuVendor::Amd,
                0x8086 => GpuVendor::Intel,
                0x1234 | 0x1AF4 | 0x1B36 => GpuVendor::VirtIoOrQemu,
                _ => GpuVendor::Other,
            };
            out.compute_capable = matches!(out.vendor, GpuVendor::Nvidia | GpuVendor::Amd | GpuVendor::Intel);

            let bar0_lo = unsafe { pci_read32(d.bus, d.dev, d.func, 0x10) };
            let bar0_hi = unsafe { pci_read32(d.bus, d.dev, d.func, 0x14) };
            let is_64bit = ((bar0_lo >> 1) & 0x03) == 0x02;
            let base_lo = (bar0_lo & 0xFFFF_FFF0) as u64;
            let bar0 = if is_64bit { base_lo | ((bar0_hi as u64) << 32) } else { base_lo };
            if bar0 != 0 && bar0 != 0xFFFF_FFFF_FFFF_FFF0 {
                out.bar0_mmio = bar0;
                // Read NVIDIA PMC_BOOT_0 (0x0000) or AMD/Intel/QEMU device MMIO ID
                if matches!(out.vendor, GpuVendor::Nvidia | GpuVendor::Amd | GpuVendor::Intel) {
                    out.pmc_boot_id = unsafe { core::ptr::read_volatile(bar0 as *const u32) };
                }
            }
            // Prefer discrete NVIDIA/AMD GPU if multiple display adapters exist
            if matches!(out.vendor, GpuVendor::Nvidia | GpuVendor::Amd) {
                break;
            }
        }
    }

    out
}
