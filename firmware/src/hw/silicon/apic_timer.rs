//! x2APIC / IOAPIC / HPET / TSC Calibration, VT-x/AMD-V, HWP/CPPC & NUMA Topology
use crate::hw::cpu::CpuProbe;
use core::arch::x86_64::__cpuid;

const HPET_BASE: usize = 0xFED0_0000;
const IOAPIC_BASE: usize = 0xFEC0_0000;

pub struct ApicHpetProbe {
    pub hpet_present: bool,
    pub hpet_period_fs: u32,
    pub ioapic_id: u8,
    pub tsc_khz: u32,
    pub vtx_or_svm: bool,
    pub hwp_or_cppc: bool,
    pub spec_ctrl: bool,
    pub cache_topo_leaf: bool,
}

pub fn probe_apic_hpet_topo(cpu: &CpuProbe, _lapic_addr: u64) -> ApicHpetProbe {
    // HPET General Capabilities & ID Register (0xFED00000)
    let hpet_cap = unsafe { core::ptr::read_volatile(HPET_BASE as *const u64) };
    let hpet_period_fs = (hpet_cap >> 32) as u32;
    let hpet_present = hpet_cap != 0xFFFF_FFFF_FFFF_FFFF && hpet_period_fs > 0 && hpet_period_fs < 100_000_000;

    // IOAPIC Version / ID probe (0xFEC00000 index, 0xFEC00010 data)
    let ioapic_id = unsafe {
        core::ptr::write_volatile(IOAPIC_BASE as *mut u32, 0x00);
        let v = core::ptr::read_volatile((IOAPIC_BASE + 0x10) as *const u32);
        if v == 0xFFFF_FFFF { 0xFF } else { ((v >> 24) & 0x0F) as u8 }
    };

    // CPUID.0x15 TSC/Crystal clock ratio
    let max_leaf = __cpuid(0).eax;
    let tsc_khz = if max_leaf >= 0x15 {
        let c15 = __cpuid(0x15);
        if c15.eax != 0 && c15.ebx != 0 && c15.ecx != 0 {
            ((c15.ecx as u64 * c15.ebx as u64) / (c15.eax as u64 * 1000)) as u32
        } else {
            0
        }
    } else {
        0
    };

    let c1 = __cpuid(1);
    let vmx = (c1.ecx & (1 << 5)) != 0;
    let ext_max = __cpuid(0x8000_0000).eax;
    let svm = if ext_max >= 0x8000_0001 {
        (__cpuid(0x8000_0001).ecx & (1 << 2)) != 0
    } else {
        false
    };

    let hwp = if max_leaf >= 0x06 {
        (__cpuid(0x06).eax & (1 << 7)) != 0
    } else {
        false
    };

    let spec_ctrl = if max_leaf >= 0x07 {
        (__cpuid(0x07).edx & (1 << 26)) != 0
    } else {
        false
    };

    let cache_topo_leaf = max_leaf >= 0x0B || max_leaf >= 0x1F;
    let _ = cpu.has_x2apic;

    ApicHpetProbe {
        hpet_present,
        hpet_period_fs,
        ioapic_id,
        tsc_khz,
        vtx_or_svm: vmx || svm,
        hwp_or_cppc: hwp,
        spec_ctrl,
        cache_topo_leaf,
    }
}
