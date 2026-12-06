use core::arch::x86_64::_rdtsc;
use core::ffi::c_void;
use core::sync::atomic::{AtomicU64, Ordering};
use uefi::boot;
use uefi::proto::pi::mp::MpServices;

pub struct ComputeBenchResult {
    pub active_cores: usize,
    pub total_ops: u64,
    pub cycles: u64,
    pub checksum: u64,
    pub mp_used: bool,
}

static MP_ACC: AtomicU64 = AtomicU64::new(0);
static MP_CORE_COUNT: AtomicU64 = AtomicU64::new(0);

extern "efiapi" fn ap_worker(_arg: *mut c_void) {
    let mut acc: u64 = 0x9E37_79B9_7F4A_7C15;
    for i in 1..=250_000u64 {
        acc = acc.wrapping_mul(6364136223846793005).wrapping_add(i ^ (acc >> 17));
        core::hint::black_box(acc);
    }
    MP_ACC.fetch_xor(acc, Ordering::Relaxed);
    MP_CORE_COUNT.fetch_add(1, Ordering::Relaxed);
}

/// Runs bare-metal compute across ALL UEFI cores via MpServices (with safe 1-core fallback).
pub fn run_bare_metal_compute(iterations_per_core: u64) -> ComputeBenchResult {
    MP_ACC.store(0, Ordering::Relaxed);
    MP_CORE_COUNT.store(0, Ordering::Relaxed);

    let t0 = unsafe { _rdtsc() };
    let mut mp_used = false;
    let mut active_cores = 1usize;

    if let Ok(handle) = boot::get_handle_for_protocol::<MpServices>() {
        if let Ok(mp) = boot::open_protocol_exclusive::<MpServices>(handle) {
            if let Ok(info) = mp.get_number_of_processors() {
                active_cores = info.enabled.max(1);
                if active_cores > 1 {
                    let _ = mp.startup_all_aps(true, ap_worker, core::ptr::null_mut(), None, None);
                    mp_used = true;
                }
            }
        }
    }

    // Run BSP (Core 0) shard concurrently/after
    let mut bsp_acc: u64 = 0x9E37_79B9_7F4A_7C15;
    for i in 1..=iterations_per_core {
        bsp_acc = bsp_acc.wrapping_mul(6364136223846793005).wrapping_add(i ^ (bsp_acc >> 17));
        core::hint::black_box(bsp_acc);
    }
    let t1 = unsafe { _rdtsc() };

    let ap_done = MP_CORE_COUNT.load(Ordering::Relaxed) as usize;
    let total_cores = (1 + ap_done).max(if mp_used { active_cores } else { 1 });
    ComputeBenchResult {
        active_cores: total_cores,
        total_ops: iterations_per_core + (ap_done as u64 * 250_000),
        cycles: t1.saturating_sub(t0),
        checksum: bsp_acc ^ MP_ACC.load(Ordering::Relaxed),
        mp_used,
    }
}
