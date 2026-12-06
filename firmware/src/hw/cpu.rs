use raw_cpuid::CpuId;

pub struct CpuProbe {
    pub vendor: [u8; 12],
    pub brand: [u8; 48],
    pub brand_len: usize,
    pub has_aes_ni: bool,
    pub has_avx2: bool,
    pub has_rdrand: bool,
    pub has_x2apic: bool,
    pub logical_cpus: u8,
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
        logical_cpus: fi.as_ref().map(|f| f.max_logical_processor_ids()).unwrap_or(1),
    }
}
