#![no_main]
#![no_std]

extern crate alloc;

mod compute;
mod hw;
mod net;

use core::str;
use uefi::prelude::*;
use uefi::println;

#[entry]
fn main() -> Status {
    uefi::helpers::init().unwrap();

    println!("============================================================");
    println!("  KeevGO Bare-Metal Compute Firmware v0.3 (Full HW Suite)");
    println!("  Adaptive Any-PC Hardware Layer + AEAD Security");
    println!("============================================================");

    // 1. CPU & SIMD capabilities
    let cpu = hw::cpu::probe_cpu();
    let vendor_str = str::from_utf8(&cpu.vendor).unwrap_or("Unknown");
    let brand_str = str::from_utf8(&cpu.brand[..cpu.brand_len]).unwrap_or("x86_64 CPU");
    println!("[CPU]  Vendor={} | Brand={}", vendor_str, brand_str);
    println!(
        "[CPU]  Cores={} | AES-NI={} AVX2={} RDRAND={} x2APIC={}",
        cpu.logical_cpus, cpu.has_aes_ni, cpu.has_avx2, cpu.has_rdrand, cpu.has_x2apic
    );

    // 2. Physical Memory Map
    let mem = hw::mem::probe_memory();
    println!(
        "[MEM]  Usable={} MB | Regions={} | LargestBlock={} MB (@0x{:x})",
        mem.usable_mb, mem.total_regions, mem.largest_block_mb, mem.largest_block_phys
    );

    // 3. ACPI Tables (MADT APICs, MCFG ECAM) + Embedded Controller
    let acpi = hw::acpi_ec::probe_acpi_and_ec();
    println!(
        "[ACPI] Present={} (rev {}) | LAPIC=0x{:x} | MADT_Cores={} | MCFG_ECAM=0x{:x} | EC={} (0x{:02x})",
        acpi.present,
        acpi.revision,
        acpi.lapic_addr,
        acpi.madt_cores,
        acpi.mcfg_ecam_base,
        acpi.ec_present,
        acpi.ec_status
    );

    // 4. PCIe Bus Enumeration
    let mut devs = [hw::pci::PciDeviceInfo {
        bus: 0,
        dev: 0,
        func: 0,
        vendor_id: 0,
        device_id: 0,
        class_code: 0,
        subclass: 0,
    }; 32];
    let n_devs = hw::pci::scan_pci_bus(&mut devs);
    println!("[PCIe] Found {} functions:", n_devs);
    for d in &devs[..n_devs] {
        println!(
            "  - {:02x}:{:02x}.{} [{:04x}:{:04x}] {}",
            d.bus,
            d.dev,
            d.func,
            d.vendor_id,
            d.device_id,
            hw::pci::describe_class(d.class_code, d.subclass)
        );
    }

    // 5. NVMe MMIO + Universal UEFI BlockIO Storage
    let nvme = hw::nvme::probe_nvme(&devs[..n_devs]);
    println!(
        "[DISK] NVMe={} (BAR0=0x{:x}, v{}.{}, Ready={}) | BlockDevs={} | Total={} MB | RawReadOK={}",
        nvme.present,
        nvme.bar0_phys,
        nvme.version_major,
        nvme.version_minor,
        nvme.ready,
        nvme.block_devices,
        nvme.total_storage_mb,
        nvme.raw_read_ok
    );

    // 6. Display Framebuffer (GOP) & Input HID
    let disp = hw::display::probe_display();
    let inp = hw::input::probe_input();
    println!(
        "[DISP] GOP={} ({}x{}, stride={}, FB=0x{:x}, {} KB, FrameHash=0x{:016x}, {}B sampled) | Input(KB={}, Pointer={})",
        disp.present, disp.width, disp.height, disp.stride, disp.fb_base, disp.fb_size_kb,
        disp.sample_hash, disp.sampled_bytes, inp.keyboard_ready, inp.pointer_ready
    );

    // 7. Hardware RDRAND, TPM 2.0 & ChaCha20-Poly1305 AEAD Self-Test
    let sec = hw::crypto_tpm::probe_security_and_hash(&cpu.brand[..cpu.brand_len]);
    println!(
        "[SEC]  RDRAND={} | TPM2={} (0x{:08x}) | ChaCha20-Poly1305={}",
        sec.rdrand_ok, sec.tpm2_present, sec.tpm2_vid_did, sec.aead_verified
    );
    print_hex_id(&sec.node_hash);

    // 8. Multi-Core Bare-Metal CPU Compute Kernel (UEFI MpServices + RDTSC)
    let bench = compute::run_bare_metal_compute(250_000);
    println!(
        "[COMP] Cores={} (MP={}) | TotalOps={} | {} cycles | checksum=0x{:016x}",
        bench.active_cores, bench.mp_used, bench.total_ops, bench.cycles, bench.checksum
    );

    // 9. Universal Network Hardware Check (UEFI SNP + smoltcp DHCP)
    net::uefi_net::connect_and_probe_vps();

    println!("[READY] Full Hardware Suite Complete. Halting in 5s...");
    uefi::boot::stall(5_000_000);
    Status::SUCCESS
}

fn print_hex_id(bytes: &[u8; 32]) {
    uefi::print!("[ID]   Node Fingerprint: ");
    for b in &bytes[..8] {
        uefi::print!("{:02x}", b);
    }
    println!("");
}
