use core::arch::asm;

const EC_DATA_PORT: u16 = 0x62;
const EC_CMD_PORT: u16 = 0x66;
const EC_CMD_READ: u8 = 0x80;
const EC_OBF: u8 = 0x01;
const EC_IBF: u8 = 0x02;

pub struct EcSensorTelemetry {
    pub ec_active: bool,
    pub battery_pct: Option<u8>,
    pub battery_mah: Option<u16>,
    pub ac_online: Option<bool>,
    pub fan_pwm_pct: Option<u8>,
    pub fan_rpm: Option<u16>,
    pub board_temp_c: Option<u8>,
    pub vrm_temp_c: Option<u8>,
    pub als_lux: Option<u8>,
    pub lid_closed: Option<bool>,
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

fn wait_ec_ibf_clear() -> bool {
    for _ in 0..4096 {
        let st = unsafe { inb(EC_CMD_PORT) };
        if st == 0xFF {
            return false;
        }
        if (st & EC_IBF) == 0 {
            return true;
        }
        core::hint::spin_loop();
    }
    false
}

fn wait_ec_obf_set() -> bool {
    for _ in 0..4096 {
        let st = unsafe { inb(EC_CMD_PORT) };
        if st == 0xFF {
            return false;
        }
        if (st & EC_OBF) != 0 {
            return true;
        }
        core::hint::spin_loop();
    }
    false
}

/// Reads a single ACPI Embedded Controller RAM byte safely with bounded timeouts.
pub fn ec_read_byte(offset: u8) -> Option<u8> {
    if !wait_ec_ibf_clear() {
        return None;
    }
    unsafe { outb(EC_CMD_PORT, EC_CMD_READ) };
    if !wait_ec_ibf_clear() {
        return None;
    }
    unsafe { outb(EC_DATA_PORT, offset) };
    if !wait_ec_obf_set() {
        return None;
    }
    Some(unsafe { inb(EC_DATA_PORT) })
}

pub struct EcProfile {
    pub brand: &'static str,
    pub power_flags: u8,
    pub bat_pct: u8,
    pub bat_mah_lo: u8,
    pub fan_pwm: u8,
    pub fan_rpm_lo: u8,
    pub board_temp: u8,
    pub vrm_temp: u8,
    pub als: u8,
}

/// Selects a brand-specific EC offset profile with safe Generic fallback.
pub fn select_ec_profile(smbios_mfg: &str) -> EcProfile {
    if smbios_mfg.contains("Dell") {
        EcProfile { brand: "Dell", power_flags: 0x03, bat_pct: 0xA4, bat_mah_lo: 0xA6, fan_pwm: 0x93, fan_rpm_lo: 0x94, board_temp: 0x78, vrm_temp: 0x7A, als: 0xB0 }
    } else if smbios_mfg.contains("HP") || smbios_mfg.contains("Hewlett") {
        EcProfile { brand: "HP", power_flags: 0x03, bat_pct: 0xA0, bat_mah_lo: 0xA2, fan_pwm: 0x2E, fan_rpm_lo: 0x30, board_temp: 0x70, vrm_temp: 0x72, als: 0xB0 }
    } else if smbios_mfg.contains("LENOVO") || smbios_mfg.contains("Lenovo") {
        EcProfile { brand: "Lenovo", power_flags: 0x3B, bat_pct: 0xA4, bat_mah_lo: 0xA6, fan_pwm: 0x2F, fan_rpm_lo: 0x84, board_temp: 0x78, vrm_temp: 0x7A, als: 0xB0 }
    } else {
        EcProfile { brand: "Generic", power_flags: 0x03, bat_pct: 0xA4, bat_mah_lo: 0xA6, fan_pwm: 0x93, fan_rpm_lo: 0x94, board_temp: 0x78, vrm_temp: 0x7A, als: 0xB0 }
    }
}

/// Probes brand-aware ACPI EC sensor offsets with strict range validation.
pub fn probe_ec_sensors(ec_present: bool, smbios_mfg: &str) -> EcSensorTelemetry {
    let mut out = EcSensorTelemetry {
        ec_active: false,
        battery_pct: None,
        battery_mah: None,
        ac_online: None,
        fan_pwm_pct: None,
        fan_rpm: None,
        board_temp_c: None,
        vrm_temp_c: None,
        als_lux: None,
        lid_closed: None,
    };

    if !ec_present {
        return out;
    }

    let prof = select_ec_profile(smbios_mfg);

    // Verify EC responds to a standard read before querying sensor offsets
    let Some(power_flags) = ec_read_byte(prof.power_flags) else {
        return out;
    };
    out.ec_active = true;
    out.ac_online = Some((power_flags & 0x01) != 0);
    out.lid_closed = Some((power_flags & 0x04) != 0);

    if let Some(pct) = ec_read_byte(prof.bat_pct) {
        if pct <= 100 {
            out.battery_pct = Some(pct);
        }
    }
    if let (Some(lo), Some(hi)) = (ec_read_byte(prof.bat_mah_lo), ec_read_byte(prof.bat_mah_lo.saturating_add(1))) {
        let mah = ((hi as u16) << 8) | (lo as u16);
        if mah > 0 && mah < 20000 {
            out.battery_mah = Some(mah);
        }
    }
    if let Some(pwm) = ec_read_byte(prof.fan_pwm) {
        if pwm <= 100 {
            out.fan_pwm_pct = Some(pwm);
        }
    }
    if let (Some(lo), Some(hi)) = (ec_read_byte(prof.fan_rpm_lo), ec_read_byte(prof.fan_rpm_lo.saturating_add(1))) {
        let rpm = ((hi as u16) << 8) | (lo as u16);
        if rpm < 15000 {
            out.fan_rpm = Some(rpm);
        }
    }
    if let Some(t_board) = ec_read_byte(prof.board_temp) {
        if t_board > 5 && t_board < 125 {
            out.board_temp_c = Some(t_board);
        }
    }
    if let Some(t_vrm) = ec_read_byte(prof.vrm_temp) {
        if t_vrm > 5 && t_vrm < 135 {
            out.vrm_temp_c = Some(t_vrm);
        }
    }
    if let Some(als) = ec_read_byte(prof.als) {
        out.als_lux = Some(als);
    }

    out
}
