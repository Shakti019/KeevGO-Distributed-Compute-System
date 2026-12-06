//! High-Speed Buses: Thunderbolt/USB4 NHI, PCIe Capabilities & Legacy/LPSS Serial UART
use crate::hw::pci::{pci_read32, PciDeviceInfo};
use core::arch::asm;

pub struct BusProbe {
    pub thunderbolt_nhi: bool,
    pub serial_com1_ready: bool,
    pub pcie_lpss_uart: bool,
    pub pcie_cap_count: u8,
}

pub fn probe_buses(devs: &[PciDeviceInfo]) -> BusProbe {
    let mut out = BusProbe {
        thunderbolt_nhi: false,
        serial_com1_ready: false,
        pcie_lpss_uart: false,
        pcie_cap_count: 0,
    };

    // Safe COM1 (0x3F8) scratchpad check
    let ier: u8;
    unsafe {
        asm!("in al, dx", in("dx") 0x3F9u16, out("al") ier, options(nomem, nostack, preserves_flags));
    }
    out.serial_com1_ready = ier != 0xFF;

    for d in devs {
        let class_reg = unsafe { pci_read32(d.bus, d.dev, d.func, 0x08) };
        let prog_if = ((class_reg >> 8) & 0xFF) as u8;
        if d.class_code == 0x0C && d.subclass == 0x03 && prog_if == 0x40 {
            out.thunderbolt_nhi = true;
        } else if d.class_code == 0x07 && d.subclass == 0x00 {
            out.pcie_lpss_uart = true;
        }
        let status = (unsafe { pci_read32(d.bus, d.dev, d.func, 0x04) } >> 16) as u16;
        if (status & (1 << 4)) != 0 {
            out.pcie_cap_count = out.pcie_cap_count.saturating_add(1);
        }
    }

    out
}
