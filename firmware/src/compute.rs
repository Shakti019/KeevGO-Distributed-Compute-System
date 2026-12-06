use core::arch::x86_64::_rdtsc;

pub struct ComputeBenchResult {
    pub iterations: u64,
    pub cycles: u64,
    pub checksum: u64,
}

/// Runs a deterministic bare-metal integer + hash compute kernel timed by hardware RDTSC.
pub fn run_bare_metal_compute(iterations: u64) -> ComputeBenchResult {
    let t0 = unsafe { _rdtsc() };
    let mut acc: u64 = 0x9E37_79B9_7F4A_7C15;
    for i in 1..=iterations {
        acc = acc.wrapping_mul(6364136223846793005).wrapping_add(i ^ (acc >> 17));
        core::hint::black_box(acc);
    }
    let t1 = unsafe { _rdtsc() };
    ComputeBenchResult {
        iterations,
        cycles: t1.saturating_sub(t0),
        checksum: acc,
    }
}
