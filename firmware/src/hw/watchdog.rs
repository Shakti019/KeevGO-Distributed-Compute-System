//! Hardware & UEFI Watchdog Timer Guard for Self-Healing Compute Nodes
use uefi::boot;

pub struct WatchdogStatus {
    pub armed: bool,
    pub timeout_secs: usize,
}

/// Arms (or pets) the UEFI hardware watchdog timer; 0 disables it.
pub fn configure_watchdog(timeout_secs: usize) -> WatchdogStatus {
    let ok = boot::set_watchdog_timer(timeout_secs, 0x4B45_4556, None).is_ok();
    WatchdogStatus {
        armed: ok && timeout_secs > 0,
        timeout_secs,
    }
}
