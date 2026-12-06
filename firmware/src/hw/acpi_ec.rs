use core::arch::asm;
use uefi::table::cfg::{ACPI2_GUID, ACPI_GUID};

pub struct AcpiSummary {
    pub present: bool,
    pub revision: u8,
    pub lapic_addr: u64,
    pub madt_cores: usize,
    pub lapic_ids: [u8; 32],
    pub mcfg_ecam_base: u64,
    pub ec_present: bool,
    pub ec_status: u8,
}

#[repr(C, packed)]
struct RsdpV2 {
    signature: [u8; 8],
    checksum: u8,
    oem_id: [u8; 6],
    revision: u8,
    rsdt_addr: u32,
    length: u32,
    xsdt_addr: u64,
    ext_checksum: u8,
    reserved: [u8; 3],
}

#[repr(C, packed)]
struct SdtHeader {
    signature: [u8; 4],
    length: u32,
    revision: u8,
    checksum: u8,
    oem_id: [u8; 6],
    oem_table_id: [u8; 8],
    oem_rev: u32,
    creator_id: u32,
    creator_rev: u32,
}

pub fn probe_acpi_and_ec() -> AcpiSummary {
    let mut out = AcpiSummary {
        present: false,
        revision: 0,
        lapic_addr: 0,
        madt_cores: 0,
        lapic_ids: [0u8; 32],
        mcfg_ecam_base: 0,
        ec_present: false,
        ec_status: 0xFF,
    };

    // Safe Embedded Controller status port probe (0x66)
    let ec_st: u8;
    unsafe {
        asm!("in al, dx", in("dx") 0x66u16, out("al") ec_st, options(nomem, nostack, preserves_flags));
    }
    out.ec_status = ec_st;
    out.ec_present = ec_st != 0xFF;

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

    let rsdp = unsafe { &*(addr as *const RsdpV2) };
    if &rsdp.signature != b"RSD PTR " {
        return out;
    }
    out.present = true;
    out.revision = rsdp.revision;

    let use_xsdt = rsdp.revision >= 2 && rsdp.xsdt_addr != 0;
    let sdt_base = if use_xsdt { rsdp.xsdt_addr as usize } else { rsdp.rsdt_addr as usize };
    if sdt_base == 0 {
        return out;
    }

    let hdr = unsafe { &*(sdt_base as *const SdtHeader) };
    let hdr_len = core::mem::size_of::<SdtHeader>();
    let total_len = hdr.length as usize;
    if total_len <= hdr_len || total_len > 65536 {
        return out;
    }

    let entry_size = if use_xsdt { 8 } else { 4 };
    let count = (total_len - hdr_len) / entry_size;
    let entries_base = sdt_base + hdr_len;

    for i in 0..count {
        let tbl_addr = unsafe {
            if use_xsdt {
                core::ptr::read_unaligned((entries_base + i * 8) as *const u64) as usize
            } else {
                core::ptr::read_unaligned((entries_base + i * 4) as *const u32) as usize
            }
        };
        if tbl_addr == 0 {
            continue;
        }
        let th = unsafe { &*(tbl_addr as *const SdtHeader) };
        if &th.signature == b"APIC" {
            parse_madt(tbl_addr, th.length as usize, &mut out);
        } else if &th.signature == b"MCFG" && th.length as usize >= hdr_len + 8 + 16 {
            let ecam = unsafe { core::ptr::read_unaligned((tbl_addr + hdr_len + 8) as *const u64) };
            out.mcfg_ecam_base = ecam;
        }
    }

    out
}

fn parse_madt(base: usize, total_len: usize, out: &mut AcpiSummary) {
    let hdr_len = core::mem::size_of::<SdtHeader>();
    if total_len < hdr_len + 8 {
        return;
    }
    let lapic32 = unsafe { core::ptr::read_unaligned((base + hdr_len) as *const u32) };
    out.lapic_addr = lapic32 as u64;

    let mut off = hdr_len + 8;
    while off + 2 <= total_len {
        let rec_type = unsafe { core::ptr::read_volatile((base + off) as *const u8) };
        let rec_len = unsafe { core::ptr::read_volatile((base + off + 1) as *const u8) } as usize;
        if rec_len < 2 || off + rec_len > total_len {
            break;
        }
        // Type 0 = Processor Local APIC, byte +3 = APIC ID, byte +4..8 = flags (bit 0 = enabled)
        if rec_type == 0 && rec_len >= 8 {
            let apic_id = unsafe { core::ptr::read_volatile((base + off + 3) as *const u8) };
            let flags = unsafe { core::ptr::read_unaligned((base + off + 4) as *const u32) };
            if (flags & 0x01) != 0 && out.madt_cores < out.lapic_ids.len() {
                out.lapic_ids[out.madt_cores] = apic_id;
                out.madt_cores += 1;
            }
        }
        off += rec_len;
    }
}
