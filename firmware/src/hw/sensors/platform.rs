//! Platform Sensors: Super I/O (0x2E/0x4E), I2C HID Motion/Biometrics & TEE/ME/PSP
use crate::hw::pci::PciDeviceInfo;
use core::arch::asm;

pub struct PlatformProbe {
    pub superio_chip_id: u16,
    pub i2c_hid_present: bool,
    pub intel_csme_heci: bool,
    pub amd_psp: bool,
}

#[inline]
unsafe fn read_sio(port: u16, reg: u8) -> u8 {
    let val: u8;
    asm!("out dx, al", in("dx") port, in("al") reg, options(nomem, nostack, preserves_flags));
    asm!("in al, dx", in("dx") port + 1, out("al") val, options(nomem, nostack, preserves_flags));
    val
}

/// Safely probes Super I/O chip ID (Nuvoton/ITE/Fintek) and PCIe I2C/CSME/PSP devices.
pub fn probe_platform_devices(devs: &[PciDeviceInfo]) -> PlatformProbe {
    // Read Super I/O ID registers 0x20/0x21 at 0x2E without writing unlock sequences
    let hi = unsafe { read_sio(0x2E, 0x20) };
    let lo = unsafe { read_sio(0x2E, 0x21) };
    let sio_id = ((hi as u16) << 8) | (lo as u16);
    let superio_chip_id = if sio_id == 0xFFFF || sio_id == 0x0000 { 0 } else { sio_id };

    let mut i2c_hid_present = false;
    let mut intel_csme_heci = false;
    let mut amd_psp = false;

    for d in devs {
        if d.class_code == 0x0C && d.subclass == 0x80 {
            i2c_hid_present = true;
        } else if d.class_code == 0x07 && d.subclass == 0x80 && d.vendor_id == 0x8086 {
            intel_csme_heci = true;
        } else if d.class_code == 0x10 && d.subclass == 0x80 && d.vendor_id == 0x1022 {
            amd_psp = true;
        }
    }

    PlatformProbe {
        superio_chip_id,
        i2c_hid_present,
        intel_csme_heci,
        amd_psp,
    }
}
