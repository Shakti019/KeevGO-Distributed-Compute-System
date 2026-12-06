use crate::hw::pci::{pci_read32, PciDeviceInfo};
use chacha20poly1305::{
    aead::{Aead, KeyInit},
    ChaCha20Poly1305, Nonce,
};
use core::alloc::Layout;
use uefi::boot::{self, SearchType};
use uefi::Identify;
use uefi::proto::media::block::BlockIO;

#[repr(C, align(64))]
#[derive(Clone, Copy)]
pub struct NvmeSqEntry {
    pub cdw0: u32,
    pub nsid: u32,
    pub rsvd: u64,
    pub mptr: u64,
    pub prp1: u64,
    pub prp2: u64,
    pub cdw10: u32,
    pub cdw11: u32,
    pub cdw12: u32,
    pub cdw13: u32,
    pub cdw14: u32,
    pub cdw15: u32,
}

#[repr(C, align(16))]
#[derive(Clone, Copy)]
pub struct NvmeCqEntry {
    pub dw0: u32,
    pub dw1: u32,
    pub sq_head_ptr: u16,
    pub sq_id: u16,
    pub cid: u16,
    pub status: u16,
}

pub struct NvmeDmaQueues {
    pub sq_phys: u64,
    pub cq_phys: u64,
    pub doorbell_stride_bytes: u32,
    pub queue_depth: u16,
}

pub struct NvmeProbe {
    pub present: bool,
    pub bar0_phys: u64,
    pub version_major: u16,
    pub version_minor: u8,
    pub max_queue_entries: u16,
    pub doorbell_stride_bytes: u32,
    pub ready: bool,
    pub dma_queues_allocated: bool,
    pub encrypted_block_ok: bool,
    pub block_devices: usize,
    pub total_storage_mb: u64,
    pub raw_read_ok: bool,
}

/// Allocates 4KB-aligned Admin/IO Submission & Completion DMA ring buffers.
pub fn init_dma_queue_rings(bar0: u64, depth: u16) -> Option<NvmeDmaQueues> {
    if bar0 == 0 {
        return None;
    }
    let cap_hi = unsafe { core::ptr::read_volatile((bar0 + 0x04) as *const u32) };
    let dstrd = cap_hi & 0x0F;
    let doorbell_stride_bytes = 4u32 << dstrd;

    let sq_layout = Layout::from_size_align(4096, 4096).ok()?;
    let cq_layout = Layout::from_size_align(4096, 4096).ok()?;
    let sq_ptr = unsafe { alloc::alloc::alloc_zeroed(sq_layout) };
    let cq_ptr = unsafe { alloc::alloc::alloc_zeroed(cq_layout) };
    if sq_ptr.is_null() || cq_ptr.is_null() {
        return None;
    }

    Some(NvmeDmaQueues {
        sq_phys: sq_ptr as u64,
        cq_phys: cq_ptr as u64,
        doorbell_stride_bytes,
        queue_depth: depth.min(64),
    })
}

/// Verifies ChaCha20-Poly1305 encrypted block sealing/unsealing for NVMe LBA payloads.
pub fn verify_encrypted_block_roundtrip(key: &[u8; 32], lba: u64, payload: &[u8]) -> bool {
    let cipher = ChaCha20Poly1305::new(key.into());
    let mut nonce_bytes = [0u8; 12];
    nonce_bytes[..8].copy_from_slice(&lba.to_le_bytes());
    let nonce = Nonce::from_slice(&nonce_bytes);
    match cipher.encrypt(nonce, payload) {
        Ok(ct) => match cipher.decrypt(nonce, ct.as_ref()) {
            Ok(pt) => pt.as_slice() == payload,
            Err(_) => false,
        },
        Err(_) => false,
    }
}

/// Fault-tolerant NVMe BAR0 MMIO + DMA Queue setup + universal UEFI BlockIO raw disk probe.
pub fn probe_nvme(devs: &[PciDeviceInfo], storage_key: &[u8; 32]) -> NvmeProbe {
    let mut out = NvmeProbe {
        present: false,
        bar0_phys: 0,
        version_major: 0,
        version_minor: 0,
        max_queue_entries: 0,
        doorbell_stride_bytes: 0,
        ready: false,
        dma_queues_allocated: false,
        encrypted_block_ok: false,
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
                if let Some(q) = init_dma_queue_rings(bar0, out.max_queue_entries) {
                    out.doorbell_stride_bytes = q.doorbell_stride_bytes;
                    out.dma_queues_allocated = true;
                }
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
                        out.encrypted_block_ok = verify_encrypted_block_roundtrip(storage_key, 0, &buf);
                    }
                }
            }
        }
    }

    out
}
