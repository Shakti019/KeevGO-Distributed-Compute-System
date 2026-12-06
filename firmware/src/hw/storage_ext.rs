//! Extended Storage Controllers: AHCI/SATA, Intel VMD RAID Fallback, SDHCI & GPT Parser
use crate::hw::pci::{pci_read32, PciDeviceInfo};
use uefi::boot::{self, SearchType};
use uefi::proto::media::block::BlockIO;
use uefi::Identify;

pub struct StorageExtProbe {
    pub ahci_present: bool,
    pub ahci_ports_impl: u32,
    pub intel_vmd_present: bool,
    pub sdhci_present: bool,
    pub gpt_detected: bool,
    pub gpt_partitions: u32,
}

pub fn probe_extended_storage(devs: &[PciDeviceInfo]) -> StorageExtProbe {
    let mut out = StorageExtProbe {
        ahci_present: false,
        ahci_ports_impl: 0,
        intel_vmd_present: false,
        sdhci_present: false,
        gpt_detected: false,
        gpt_partitions: 0,
    };

    for d in devs {
        if d.class_code == 0x01 && d.subclass == 0x06 {
            out.ahci_present = true;
            // AHCI ABAR is BAR5 (0x24)
            let bar5 = unsafe { pci_read32(d.bus, d.dev, d.func, 0x24) } & 0xFFFF_FFF0;
            if bar5 != 0 && bar5 != 0xFFFF_FFF0 {
                let pi = unsafe { core::ptr::read_volatile((bar5 as usize + 0x0C) as *const u32) };
                out.ahci_ports_impl = pi;
            }
        } else if (d.class_code == 0x01 && d.subclass == 0x04)
            || (d.vendor_id == 0x8086 && (d.device_id == 0x09A0 || d.device_id == 0x9A0B || d.device_id == 0x467F))
        {
            out.intel_vmd_present = true;
        } else if d.class_code == 0x08 && d.subclass == 0x05 {
            out.sdhci_present = true;
        }
    }

    // Read LBA 1 via universal UEFI BlockIO to detect GPT ("EFI PART") on any disk brand
    if let Ok(handles) = boot::locate_handle_buffer(SearchType::ByProtocol(&BlockIO::GUID)) {
        for h in handles.iter() {
            if let Ok(bio) = boot::open_protocol_exclusive::<BlockIO>(*h) {
                let media = bio.media();
                if media.is_logical_partition() || !media.is_media_present() || media.last_block() < 2 {
                    continue;
                }
                let blk_sz = media.block_size() as usize;
                if blk_sz >= 512 && blk_sz <= 4096 {
                    let mut buf = alloc::vec![0u8; blk_sz];
                    if bio.read_blocks(media.media_id(), 1, &mut buf).is_ok() && &buf[0..8] == b"EFI PART" {
                        out.gpt_detected = true;
                        out.gpt_partitions = u32::from_le_bytes(buf[80..84].try_into().unwrap_or([0; 4]));
                        break;
                    }
                }
            }
        }
    }

    out
}
