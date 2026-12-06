use crate::hw::pci::{pci_read32, PciDeviceInfo};

pub struct WifiProbe {
    pub present: bool,
    pub vendor_id: u16,
    pub device_id: u16,
    pub vendor_name: &'static str,
    pub bar0_mmio: u64,
    pub hw_rev: u32,
    pub fw_dma_ready: bool,
}

/// Probes PCI Wireless Network Controllers (class 0x02, subclass 0x80).
pub fn probe_wifi(devs: &[PciDeviceInfo]) -> WifiProbe {
    let mut out = WifiProbe {
        present: false,
        vendor_id: 0,
        device_id: 0,
        vendor_name: "None",
        bar0_mmio: 0,
        hw_rev: 0,
        fw_dma_ready: false,
    };

    for d in devs {
        if d.class_code == 0x02 && d.subclass == 0x80 {
            out.present = true;
            out.vendor_id = d.vendor_id;
            out.device_id = d.device_id;
            out.vendor_name = match d.vendor_id {
                0x8086 => "Intel Wi-Fi",
                0x10EC => "Realtek Wi-Fi",
                0x17CB => "Qualcomm Atheros",
                0x14C3 => "MediaTek Wi-Fi",
                0x14E4 => "Broadcom Wi-Fi",
                _ => "Generic Wi-Fi",
            };
            let bar0_lo = unsafe { pci_read32(d.bus, d.dev, d.func, 0x10) };
            let bar0_hi = unsafe { pci_read32(d.bus, d.dev, d.func, 0x14) };
            let is_64bit = ((bar0_lo >> 1) & 0x03) == 0x02;
            let base_lo = (bar0_lo & 0xFFFF_FFF0) as u64;
            let bar0 = if is_64bit { base_lo | ((bar0_hi as u64) << 32) } else { base_lo };
            if bar0 != 0 && bar0 != 0xFFFF_FFFF_FFFF_FFF0 {
                out.bar0_mmio = bar0;
                // Intel CSR_HW_REV (BAR0 + 0x028) or Realtek SYS_CFG (BAR0 + 0x000)
                let rev_off = if d.vendor_id == 0x8086 { 0x028 } else { 0x000 };
                let hw_rev = unsafe { core::ptr::read_volatile((bar0 + rev_off) as *const u32) };
                out.hw_rev = hw_rev;
                out.fw_dma_ready = hw_rev != 0xFFFF_FFFF && hw_rev != 0;
            }
            break;
        }
    }

    out
}
