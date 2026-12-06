use uefi::boot::{self, MemoryType};
use uefi::mem::memory_map::MemoryMap;

pub struct MemoryProbe {
    pub usable_mb: u64,
    pub total_regions: usize,
    pub largest_block_mb: u64,
    pub largest_block_phys: u64,
}

pub fn probe_memory() -> MemoryProbe {
    let Ok(mmap) = boot::memory_map(MemoryType::LOADER_DATA) else {
        return MemoryProbe {
            usable_mb: 0,
            total_regions: 0,
            largest_block_mb: 0,
            largest_block_phys: 0,
        };
    };

    let mut usable_pages: u64 = 0;
    let mut regions: usize = 0;
    let mut best_pages: u64 = 0;
    let mut best_phys: u64 = 0;

    for desc in mmap.entries() {
        regions += 1;
        if desc.ty == MemoryType::CONVENTIONAL {
            usable_pages += desc.page_count;
            if desc.page_count > best_pages {
                best_pages = desc.page_count;
                best_phys = desc.phys_start;
            }
        }
    }

    MemoryProbe {
        usable_mb: (usable_pages * 4096) / (1024 * 1024),
        total_regions: regions,
        largest_block_mb: (best_pages * 4096) / (1024 * 1024),
        largest_block_phys: best_phys,
    }
}
