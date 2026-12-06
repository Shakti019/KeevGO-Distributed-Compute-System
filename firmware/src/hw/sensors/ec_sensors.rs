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

/// Probes standard ACPI EC sensor offsets: battery fuel gauge, fan PWM/RPM,
/// motherboard/VRM thermistors, ALS, and Hall-effect lid sensor.
pub fn probe_ec_sensors(ec_present: bool) -> EcSensorTelemetry {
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

    // Verify EC responds to a standard read before querying sensor offsets
    let Some(power_flags) = ec_read_byte(0x03) else {
        return out;
    };
    out.ec_active = true;
    out.ac_online = Some((power_flags & 0x01) != 0);
    out.lid_closed = Some((power_flags & 0x04) != 0);

    if let Some(pct) = ec_read_byte(0xA4) {
        if pct <= 100 {
            out.battery_pct = Some(pct);
        }
    }
    if let (Some(lo), Some(hi)) = (ec_read_byte(0xA6), ec_read_byte(0xA7)) {
        let mah = ((hi as u16) << 8) | (lo as u16);
        if mah > 0 && mah < 20000 {
            out.battery_mah = Some(mah);
        }
    }
    if let Some(pwm) = ec_read_byte(0x93) {
        if pwm <= 100 {
            out.fan_pwm_pct = Some(pwm);
        }
    }
    if let (Some(lo), Some(hi)) = (ec_read_byte(0x94), ec_read_byte(0x95)) {
        let rpm = ((hi as u16) << 8) | (lo as u16);
        if rpm < 15000 {
            out.fan_rpm = Some(rpm);
        }
    }
    if let Some(t_board) = ec_read_byte(0x78) {
        if t_board > 5 && t_board < 125 {
            out.board_temp_c = Some(t_board);
        }
    }
    if let Some(t_vrm) = ec_read_byte(0x7A) {
        if t_vrm > 5 && t_vrm < 135 {
            out.vrm_temp_c = Some(t_vrm);
        }
    }
    if let Some(als) = ec_read_byte(0xB0) {
        out.als_lux = Some(als);
    }

    out
}
