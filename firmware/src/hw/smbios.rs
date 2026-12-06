//! SMBIOS / DMI System & Brand Identity Probe (Dell, HP, Lenovo, Apple, QEMU, etc.)
use uefi::table::cfg::{SMBIOS3_GUID, SMBIOS_GUID};

pub struct SmbiosInfo {
    pub present: bool,
    pub major_ver: u8,
    pub minor_ver: u8,
    pub manufacturer: [u8; 48],
    pub manufacturer_len: usize,
    pub product_name: [u8; 48],
    pub product_len: usize,
    pub bios_vendor: [u8; 48],
    pub bios_len: usize,
}

#[repr(C, packed)]
struct Smbios3Eps {
    anchor: [u8; 5], // "_SM3_"
    checksum: u8,
    length: u8,
    major_ver: u8,
    minor_ver: u8,
    docrev: u8,
    eps_rev: u8,
    reserved: u8,
    struct_max_size: u32,
    struct_table_addr: u64,
}

#[repr(C, packed)]
struct Smbios2Eps {
    anchor: [u8; 4], // "_SM_"
    checksum: u8,
    length: u8,
    major_ver: u8,
    minor_ver: u8,
    max_struct_size: u16,
    eps_rev: u8,
    formatted: [u8; 5],
    inter_anchor: [u8; 5],
    inter_checksum: u8,
    table_length: u16,
    table_addr: u32,
    num_structs: u16,
    bcd_rev: u8,
}

fn copy_smbios_str(table_base: usize, table_end: usize, struct_len: usize, str_idx: u8, dst: &mut [u8; 48]) -> usize {
    if str_idx == 0 {
        return 0;
    }
    let mut ptr = table_base + struct_len;
    let mut cur_idx = 1u8;
    while ptr < table_end {
        if unsafe { *(ptr as *const u8) } == 0 {
            return 0;
        }
        let start = ptr;
        while ptr < table_end && unsafe { *(ptr as *const u8) } != 0 {
            ptr += 1;
        }
        if cur_idx == str_idx {
            let len = (ptr - start).min(48);
            for (i, slot) in dst.iter_mut().take(len).enumerate() {
                *slot = unsafe { *((start + i) as *const u8) };
            }
            return len;
        }
        cur_idx = cur_idx.saturating_add(1);
        ptr += 1;
    }
    0
}

pub fn probe_smbios() -> SmbiosInfo {
    let mut out = SmbiosInfo {
        present: false,
        major_ver: 0,
        minor_ver: 0,
        manufacturer: [0u8; 48],
        manufacturer_len: 0,
        product_name: [0u8; 48],
        product_len: 0,
        bios_vendor: [0u8; 48],
        bios_len: 0,
    };

    let mut table_addr = 0usize;
    let mut table_len = 0usize;

    let sm3_ptr = uefi::system::with_config_table(|tables| {
        tables.iter().find(|t| t.guid == SMBIOS3_GUID).map(|t| t.address as usize)
    });
    if let Some(addr) = sm3_ptr {
        if addr != 0 {
            let eps = unsafe { &*(addr as *const Smbios3Eps) };
            if &eps.anchor == b"_SM3_" && eps.struct_table_addr != 0 {
                out.present = true;
                out.major_ver = eps.major_ver;
                out.minor_ver = eps.minor_ver;
                table_addr = eps.struct_table_addr as usize;
                table_len = (eps.struct_max_size as usize).min(65536);
            }
        }
    }

    if !out.present {
        let sm2_ptr = uefi::system::with_config_table(|tables| {
            tables.iter().find(|t| t.guid == SMBIOS_GUID).map(|t| t.address as usize)
        });
        if let Some(addr) = sm2_ptr {
            if addr != 0 {
                let eps = unsafe { &*(addr as *const Smbios2Eps) };
                if &eps.anchor == b"_SM_" && eps.table_addr != 0 {
                    out.present = true;
                    out.major_ver = eps.major_ver;
                    out.minor_ver = eps.minor_ver;
                    table_addr = eps.table_addr as usize;
                    table_len = (eps.table_length as usize).min(65536);
                }
            }
        }
    }

    if !out.present || table_addr == 0 || table_len == 0 {
        return out;
    }

    let mut cur = table_addr;
    let end = table_addr + table_len;
    while cur + 4 < end {
        let stype = unsafe { *(cur as *const u8) };
        let slen = unsafe { *((cur + 1) as *const u8) } as usize;
        if slen < 4 || cur + slen > end {
            break;
        }
        if stype == 0 && slen >= 5 {
            let idx = unsafe { *((cur + 4) as *const u8) };
            out.bios_len = copy_smbios_str(cur, end, slen, idx, &mut out.bios_vendor);
        } else if stype == 1 && slen >= 6 {
            let m_idx = unsafe { *((cur + 4) as *const u8) };
            let p_idx = unsafe { *((cur + 5) as *const u8) };
            out.manufacturer_len = copy_smbios_str(cur, end, slen, m_idx, &mut out.manufacturer);
            out.product_len = copy_smbios_str(cur, end, slen, p_idx, &mut out.product_name);
        } else if stype == 127 {
            break;
        }

        // Advance past formatted section + double-null string terminator
        let mut next = cur + slen;
        while next + 1 < end {
            if unsafe { *(next as *const u8) } == 0 && unsafe { *((next + 1) as *const u8) } == 0 {
                next += 2;
                break;
            }
            next += 1;
        }
        if next <= cur {
            break;
        }
        cur = next;
    }

    out
}
