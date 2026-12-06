use crate::hw::pci::{pci_read32, PciDeviceInfo};
use uefi::boot::{self, SearchType};
use uefi::Identify;
use uefi::proto::media::block::BlockIO;

pub struct NvmeProbe {
    pub present: bool,
    pub bar0_phys: u64,
    pub version_major: u16,
    pub version_minor: u8,
    pub max_queue_entries: u16,
    pub ready: bool,
    pub block_devices: usize,
    pub total_storage_mb: u64,
    pub raw_read_ok: bool,
}

/// Fault-tolerant NVMe BAR0 MMIO + universal UEFI BlockIO raw disk probe.
pub fn probe_nvme(devs: &[PciDeviceInfo]) -> NvmeProbe {
    let mut out = NvmeProbe {
        present: false,
        bar0_phys: 0,
        version_major: 0,
        version_minor: 0,
        max_queue_entries: 0,
        ready: false,
        block_devices: 0,
        total_storage_mb: 0,
        raw_read_ok: false,
    };

    for d in devs {
        if d.class_code == 0x01 && d.subclass == 0x08 {
            let bar0_lo = unsafe { pci_read32(d.bus, d.dev, d.func, 0x10) };
            let bar0_hi = unsafe { pci_read32(d.bus, d.dev, d.func, 0x14) };
            let is_64bit = ((bar0_lo >> 1) & 0x03) == 0x02;
            let base_lo = (bar0_lo & 0xFFFF_FFF0) as u64;
            let bar0 = if is_64bit { base_lo | ((bar0_hi as u64) << 32) } else { base_lo };
            if bar0 != 0 && bar0 != 0xFFFF_FFFF_FFFF_FFF0 {
                let cap_lo = unsafe { core::ptr::read_volatile(bar0 as *const u32) };
                let vs = unsafe { core::ptr::read_volatile((bar0 + 0x08) as *const u32) };
                let csts = unsafe { core::ptr::read_volatile((bar0 + 0x1C) as *const u32) };
                out.present = true;
                out.bar0_phys = bar0;
                out.version_major = ((vs >> 16) & 0xFFFF) as u16;
                out.version_minor = ((vs >> 8) & 0xFF) as u8;
                out.max_queue_entries = ((cap_lo & 0xFFFF) as u16).saturating_add(1);
                out.ready = (csts & 0x01) == 1;
                break;
            }
        }
    }

    // Universal UEFI BlockIO scan across NVMe, SATA, USB, and virtual disks
    if let Ok(handles) = boot::locate_handle_buffer(SearchType::ByProtocol(&BlockIO::GUID)) {
        for h in handles.iter() {
            if let Ok(bio) = boot::open_protocol_exclusive::<BlockIO>(*h) {
                let media = bio.media();
                if media.is_logical_partition() || !media.is_media_present() {
                    continue;
                }
                out.block_devices += 1;
                let blk_sz = media.block_size() as u64;
                let blocks = media.last_block().saturating_add(1);
                out.total_storage_mb += (blocks * blk_sz) / (1024 * 1024);

                if !out.raw_read_ok && blk_sz <= 4096 && blk_sz >= 512 {
                    let mut buf = alloc::vec![0u8; blk_sz as usize];
                    if bio.read_blocks(media.media_id(), 0, &mut buf).is_ok() {
                        out.raw_read_ok = true;
                    }
                }
            }
        }
    }

    out
}
