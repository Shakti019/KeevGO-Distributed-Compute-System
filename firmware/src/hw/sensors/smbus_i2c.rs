use crate::hw::pci::{pci_read32, PciDeviceInfo};
use core::arch::asm;

pub struct SmbusTelemetry {
    pub controller_found: bool,
    pub io_base: u16,
    pub thermistor_temp_c: Option<u8>,
    pub als_detected: bool,
    pub smart_battery_detected: bool,
    pub responding_addrs: u8,
}

#[inline]
unsafe fn inb(port: u16) -> u8 {
    let v: u8;
    asm!("in al, dx", in("dx") port, out("al") v, options(nomem, nostack, preserves_flags));
    v
}

#[inline]
unsafe fn outb(port: u16, val: u8) {
    asm!("out dx, al", in("dx") port, in("al") val, options(nomem, nostack, preserves_flags));
}

/// Performs an Intel/AMD-compatible SMBus byte-data read (7-bit address, register cmd).
fn smbus_read_byte_data(io_base: u16, addr7: u8, reg: u8) -> Option<u8> {
    if io_base == 0 {
        return None;
    }
    let hst_sts = io_base;
    let hst_cnt = io_base + 2;
    let hst_cmd = io_base + 3;
    let xmit_slva = io_base + 4;
    let hst_d0 = io_base + 5;

    unsafe {
        // Clear pending status bits (write-1-to-clear)
        outb(hst_sts, 0xFE);
        outb(xmit_slva, (addr7 << 1) | 0x01);
        outb(hst_cmd, reg);
        // Byte Data Read command (0x48 = START | BYTE_DATA)
        outb(hst_cnt, 0x48);
    }

    for _ in 0..4096 {
        let st = unsafe { inb(hst_sts) };
        if (st & 0x01) != 0 {
            core::hint::spin_loop();
            continue;
        }
        if (st & 0x1C) != 0 {
            // DEV_ERR | BUS_ERR | FAILED
            unsafe { outb(hst_sts, 0xFE) };
            return None;
        }
        if (st & 0x02) != 0 {
            let val = unsafe { inb(hst_d0) };
            unsafe { outb(hst_sts, 0xFE) };
            return Some(val);
        }
    }
    None
}

/// Scans PCI for SMBus Host Controller (0x0C:0x05) and probes I2C thermistors, ALS, and Smart Battery.
pub fn probe_smbus_sensors(devs: &[PciDeviceInfo]) -> SmbusTelemetry {
    let mut out = SmbusTelemetry {
        controller_found: false,
        io_base: 0,
        thermistor_temp_c: None,
        als_detected: false,
        smart_battery_detected: false,
        responding_addrs: 0,
    };

    for d in devs {
        if d.class_code == 0x0C && d.subclass == 0x05 {
            out.controller_found = true;
            // BAR4 (0x20) is the standard Intel/AMD SMBus I/O base
            let bar4 = unsafe { pci_read32(d.bus, d.dev, d.func, 0x20) };
            if (bar4 & 0x01) != 0 {
                let base = (bar4 & 0xFFE0) as u16;
                if base != 0 && base != 0xFFE0 {
                    out.io_base = base;
                }
            }
            break;
        }
    }

    if out.io_base == 0 {
        return out;
    }

    // Probe common LM75/TMP75 motherboard/VRM thermistors (0x48..0x4F)
    for addr in 0x48u8..=0x4Fu8 {
        if let Some(temp) = smbus_read_byte_data(out.io_base, addr, 0x00) {
            out.responding_addrs = out.responding_addrs.saturating_add(1);
            if out.thermistor_temp_c.is_none() && temp > 0 && temp < 125 {
                out.thermistor_temp_c = Some(temp);
            }
        }
    }

    // Probe common I2C Ambient Light Sensors (0x29, 0x39, 0x44)
    for addr in [0x29u8, 0x39u8, 0x44u8] {
        if smbus_read_byte_data(out.io_base, addr, 0x00).is_some() {
            out.responding_addrs = out.responding_addrs.saturating_add(1);
            out.als_detected = true;
        }
    }

    // Probe SBS Smart Battery (0x0B)
    if smbus_read_byte_data(out.io_base, 0x0B, 0x0D).is_some() {
        out.responding_addrs = out.responding_addrs.saturating_add(1);
        out.smart_battery_detected = true;
    }

    out
}
