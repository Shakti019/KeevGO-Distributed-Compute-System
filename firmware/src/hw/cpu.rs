use core::arch::asm;
use raw_cpuid::CpuId;

pub struct CpuProbe {
    pub vendor: [u8; 12],
    pub brand: [u8; 48],
    pub brand_len: usize,
    pub has_aes_ni: bool,
    pub has_avx2: bool,
    pub has_rdrand: bool,
    pub has_x2apic: bool,
    pub is_hypervisor: bool,
    pub logical_cpus: u8,
}

pub struct CpuMsrTelemetry {
    pub msr_supported: bool,
    pub temp_c: Option<u8>,
    pub thermal_throttling: bool,
    pub pkg_energy_uj: Option<u64>,
    pub perf_ratio: Option<u8>,
    pub turbo_enabled: bool,
}

#[inline]
unsafe fn rdmsr(msr: u32) -> u64 {
    let lo: u32;
    let hi: u32;
    asm!(
        "rdmsr",
        in("ecx") msr,
        out("eax") lo,
        out("edx") hi,
        options(nomem, nostack, preserves_flags)
    );
    ((hi as u64) << 32) | (lo as u64)
}

#[inline]
unsafe fn wrmsr(msr: u32, val: u64) {
    let lo = val as u32;
    let hi = (val >> 32) as u32;
    asm!(
        "wrmsr",
        in("ecx") msr,
        in("eax") lo,
        in("edx") hi,
        options(nomem, nostack, preserves_flags)
    );
}

pub fn probe_cpu() -> CpuProbe {
    let cpuid = CpuId::new();
    let mut vendor = [0u8; 12];
    if let Some(v) = cpuid.get_vendor_info() {
        let bytes = v.as_str().as_bytes();
        let n = bytes.len().min(12);
        vendor[..n].copy_from_slice(&bytes[..n]);
    }

    let mut brand = [0u8; 48];
    let mut brand_len = 0usize;
    if let Some(b) = cpuid.get_processor_brand_string() {
        let s = b.as_str().trim();
        let bytes = s.as_bytes();
        brand_len = bytes.len().min(48);
        brand[..brand_len].copy_from_slice(&bytes[..brand_len]);
    }

    let fi = cpuid.get_feature_info();
    let efi = cpuid.get_extended_feature_info();

    CpuProbe {
        vendor,
        brand,
        brand_len,
        has_aes_ni: fi.as_ref().map(|f| f.has_aesni()).unwrap_or(false),
        has_avx2: efi.as_ref().map(|f| f.has_avx2()).unwrap_or(false),
        has_rdrand: fi.as_ref().map(|f| f.has_rdrand()).unwrap_or(false),
        has_x2apic: fi.as_ref().map(|f| f.has_x2apic()).unwrap_or(false),
        is_hypervisor: fi.as_ref().map(|f| f.has_hypervisor()).unwrap_or(false),
        logical_cpus: fi.as_ref().map(|f| f.max_logical_processor_ids()).unwrap_or(1),
    }
}

/// Safely reads IA32_THERM_STATUS (0x19C), MSR_PKG_ENERGY_STATUS (0x611 / 0xC001029B),
/// and IA32_PERF_CTL (0x199) only on bare-metal CPUs that advertise support via CPUID.
pub fn probe_cpu_msrs(cpu: &CpuProbe) -> CpuMsrTelemetry {
    let mut out = CpuMsrTelemetry {
        msr_supported: false,
        temp_c: None,
        thermal_throttling: false,
        pkg_energy_uj: None,
        perf_ratio: None,
        turbo_enabled: false,
    };

    if cpu.is_hypervisor {
        return out;
    }

    let cpuid = CpuId::new();
    let is_intel = &cpu.vendor == b"GenuineIntel";
    let is_amd = &cpu.vendor == b"AuthenticAMD";

    if is_intel {
        out.msr_supported = true;
        if let Some(tpm) = cpuid.get_thermal_power_info() {
            if tpm.has_dts() {
                let therm_status = unsafe { rdmsr(0x19C) };
                let temp_target = unsafe { rdmsr(0x1A2) };
                let tj_max = ((temp_target >> 16) & 0xFF) as u8;
                let tj_max = if tj_max == 0 { 100 } else { tj_max };
                if (therm_status & (1 << 31)) != 0 {
                    let readout = ((therm_status >> 16) & 0x7F) as u8;
                    out.temp_c = Some(tj_max.saturating_sub(readout));
                }
                out.thermal_throttling = (therm_status & 0x01) != 0;
            }
            if tpm.has_pln() || tpm.has_ptm() {
                let unit_msr = unsafe { rdmsr(0x606) };
                let energy_unit_exp = ((unit_msr >> 8) & 0x1F) as u32;
                let raw_energy = unsafe { rdmsr(0x611) } & 0xFFFF_FFFF;
                let uj = (raw_energy * 1_000_000) >> energy_unit_exp.min(24);
                out.pkg_energy_uj = Some(uj);
            }
        }
        if let Some(fi) = cpuid.get_feature_info() {
            if fi.has_eist() {
                let perf_ctl = unsafe { rdmsr(0x199) };
                out.perf_ratio = Some(((perf_ctl >> 8) & 0xFF) as u8);
                out.turbo_enabled = (perf_ctl & (1 << 32)) == 0;
            }
        }
    } else if is_amd {
        let max_ext = unsafe { core::arch::x86_64::__cpuid(0x8000_0000) }.eax;
        if max_ext >= 0x8000_0007 {
            let apm = unsafe { core::arch::x86_64::__cpuid(0x8000_0007) };
            // EDX bit 7: HW P-state, bit 14: RAPL energy reporting
            if (apm.edx & (1 << 14)) != 0 {
                out.msr_supported = true;
                let unit_msr = unsafe { rdmsr(0xC001_0299) };
                let energy_unit_exp = ((unit_msr >> 8) & 0x1F) as u32;
                let raw_energy = unsafe { rdmsr(0xC001_029B) } & 0xFFFF_FFFF;
                let uj = (raw_energy * 1_000_000) >> energy_unit_exp.min(24);
                out.pkg_energy_uj = Some(uj);
            }
        }
    }

    out
}

/// Adjusts Intel IA32_PERF_CTL P-state ratio and turbo bit when bare-metal EIST is present.
pub fn set_perf_pstate(cpu: &CpuProbe, target_ratio: u8, enable_turbo: bool) -> bool {
    if cpu.is_hypervisor || &cpu.vendor != b"GenuineIntel" {
        return false;
    }
    let cpuid = CpuId::new();
    let Some(fi) = cpuid.get_feature_info() else {
        return false;
    };
    if !fi.has_eist() {
        return false;
    }
    let mut val = unsafe { rdmsr(0x199) };
    val = (val & !0xFF00) | ((target_ratio as u64) << 8);
    if enable_turbo {
        val &= !(1u64 << 32);
    } else {
        val |= 1u64 << 32;
    }
    unsafe { wrmsr(0x199, val) };
    true
}
