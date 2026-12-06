//! UEFI Runtime Wall-Clock, CMOS RTC (0x70/0x71) & ACPI Power/Reset Control
use core::arch::asm;
use uefi::runtime::{self, ResetType};

pub struct RtcTime {
    pub year: u16,
    pub month: u8,
    pub day: u8,
    pub hour: u8,
    pub minute: u8,
    pub second: u8,
    pub uefi_rtc_ok: bool,
}

#[inline]
unsafe fn read_cmos(reg: u8) -> u8 {
    let v: u8;
    asm!("out dx, al", in("dx") 0x70u16, in("al") reg, options(nomem, nostack, preserves_flags));
    asm!("in al, dx", in("dx") 0x71u16, out("al") v, options(nomem, nostack, preserves_flags));
    v
}

#[inline]
fn bcd_to_bin(val: u8) -> u8 {
    (val & 0x0F) + ((val >> 4) * 10)
}

/// Reads wall-clock time via UEFI Runtime Services with bare-metal CMOS RTC fallback.
pub fn probe_rtc_time() -> RtcTime {
    if let Ok(t) = runtime::get_time() {
        return RtcTime {
            year: t.year(),
            month: t.month(),
            day: t.day(),
            hour: t.hour(),
            minute: t.minute(),
            second: t.second(),
            uefi_rtc_ok: true,
        };
    }

    let status_b = unsafe { read_cmos(0x0B) };
    let is_bcd = (status_b & 0x04) == 0;
    let conv = |x: u8| if is_bcd { bcd_to_bin(x) } else { x };

    RtcTime {
        year: 2000 + conv(unsafe { read_cmos(0x09) }) as u16,
        month: conv(unsafe { read_cmos(0x08) }),
        day: conv(unsafe { read_cmos(0x07) }),
        hour: conv(unsafe { read_cmos(0x04) }),
        minute: conv(unsafe { read_cmos(0x02) }),
        second: conv(unsafe { read_cmos(0x00) }),
        uefi_rtc_ok: false,
    }
}

/// Performs a clean UEFI/ACPI cold reset or shutdown when commanded.
#[allow(dead_code)]
pub fn system_reset(shutdown: bool) -> ! {
    let rt = if shutdown { ResetType::SHUTDOWN } else { ResetType::COLD };
    runtime::reset(rt, uefi::Status::SUCCESS, None);
}
