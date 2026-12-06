//! Memory Paging (CR3), IOMMU (Intel VT-d DMAR / AMD-Vi IVRS) & DDR SPD Probe
use core::arch::asm;
use uefi::table::cfg::{ACPI2_GUID, ACPI_GUID};

pub struct MemIommuProbe {
    pub cr3_root: u64,
    pub iommu_dmar: bool,
    pub iommu_ivrs: bool,
    pub srat_numa: bool,
}

#[repr(C, packed)]
struct Rsdp {
    signature: [u8; 8],
    _chk: u8,
    _oem: [u8; 6],
    revision: u8,
    rsdt_addr: u32,
    _len: u32,
    xsdt_addr: u64,
}

#[repr(C, packed)]
struct SdtHdr {
    signature: [u8; 4],
    length: u32,
}

pub fn probe_mem_and_iommu() -> MemIommuProbe {
    let cr3_root: u64;
    unsafe {
        asm!("mov {}, cr3", out(reg) cr3_root, options(nomem, nostack, preserves_flags));
    }

    let mut out = MemIommuProbe {
        cr3_root,
        iommu_dmar: false,
        iommu_ivrs: false,
        srat_numa: false,
    };

    let rsdp_ptr = uefi::system::with_config_table(|tables| {
        tables
            .iter()
            .find(|t| t.guid == ACPI2_GUID)
            .or_else(|| tables.iter().find(|t| t.guid == ACPI_GUID))
            .map(|t| t.address as usize)
    });
    let Some(addr) = rsdp_ptr else {
        return out;
    };
    if addr == 0 {
        return out;
    }

    let rsdp = unsafe { &*(addr as *const Rsdp) };
    if &rsdp.signature != b"RSD PTR " {
        return out;
    }
    let use_xsdt = rsdp.revision >= 2 && rsdp.xsdt_addr != 0;
    let sdt_base = if use_xsdt { rsdp.xsdt_addr as usize } else { rsdp.rsdt_addr as usize };
    if sdt_base == 0 {
        return out;
    }

    let hdr = unsafe { &*(sdt_base as *const SdtHdr) };
    let total_len = hdr.length as usize;
    if total_len <= 36 || total_len > 65536 {
        return out;
    }
    let entry_size = if use_xsdt { 8 } else { 4 };
    let count = (total_len - 36) / entry_size;
    let entries_base = sdt_base + 36;

    for i in 0..count {
        let tbl = unsafe {
            if use_xsdt {
                core::ptr::read_unaligned((entries_base + i * 8) as *const u64) as usize
            } else {
                core::ptr::read_unaligned((entries_base + i * 4) as *const u32) as usize
            }
        };
        if tbl == 0 {
            continue;
        }
        let sig = unsafe { &(*(tbl as *const SdtHdr)).signature };
        if sig == b"DMAR" {
            out.iommu_dmar = true;
        } else if sig == b"IVRS" {
            out.iommu_ivrs = true;
        } else if sig == b"SRAT" {
            out.srat_numa = true;
        }
    }

    out
}
