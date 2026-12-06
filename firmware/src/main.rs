#![no_main]
#![no_std]

extern crate alloc;

mod hw;
mod net;

use core::str;
use uefi::prelude::*;
use uefi::println;

#[entry]
fn main() -> Status {
    uefi::helpers::init().unwrap();

    println!("============================================================");
    println!("  KeevGO Bare-Metal Compute Firmware v0.2 (Universal UEFI)");
    println!("  Target VPS Relay: 187.55.162.65");
    println!("============================================================");

    // 1. Probe CPU & SIMD capabilities
    let cpu = hw::cpu::probe_cpu();
    let vendor_str = str::from_utf8(&cpu.vendor).unwrap_or("Unknown");
    let brand_str = str::from_utf8(&cpu.brand[..cpu.brand_len]).unwrap_or("x86_64 CPU");
    println!("[CPU] Vendor : {}", vendor_str);
    println!("[CPU] Brand  : {}", brand_str);
    println!(
        "[CPU] Cores  : {} | AES-NI={} AVX2={} RDRAND={} x2APIC={}",
        cpu.logical_cpus, cpu.has_aes_ni, cpu.has_avx2, cpu.has_rdrand, cpu.has_x2apic
    );

    // 2. Scan PCIe Bus for NIC, NVMe, GPU (graceful across all hardware)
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
    println!("[PCIe] Enumerated {} PCIe functions:", n_devs);
    for d in &devs[..n_devs] {
        println!(
            "  - {:02x}:{:02x}.{}  [{:04x}:{:04x}]  {}",
            d.bus,
            d.dev,
            d.func,
            d.vendor_id,
            d.device_id,
            hw::pci::describe_class(d.class_code, d.subclass)
        );
    }

    // 3. Adaptive NVMe BAR0 Probe (skips cleanly on SATA/non-NVMe PCs)
    let nvme = hw::nvme::probe_nvme(&devs[..n_devs]);
    if nvme.present {
        println!(
            "[NVMe] Controller BAR0=0x{:x} | Spec {}.{} | MaxQueues={} | Ready={}",
            nvme.bar0_phys, nvme.version_major, nvme.version_minor, nvme.max_queue_entries, nvme.ready
        );
    } else {
        println!("[NVMe] Not present on this board (gracefully skipped).");
    }

    // 4. Hardware RNG, TPM 2.0 & SHA-256 Hardware Node Fingerprint
    let sec = hw::crypto_tpm::probe_security_and_hash(&cpu.brand[..cpu.brand_len]);
    println!(
        "[SEC] RDRAND={} | TPM2={} (0x{:08x})",
        sec.rdrand_ok, sec.tpm2_present, sec.tpm2_vid_did
    );
    print_hex_id(&sec.node_hash);

    // 5. Universal UEFI NIC -> DHCPv4 -> Live Bare-Metal TCP Probe to VPS (187.55.162.65)
    net::uefi_net::connect_and_probe_vps();

    println!("[READY] Phase 2 Universal Hardware + VPS Probe Complete. Halting in 6s...");
    uefi::boot::stall(6_000_000);
    Status::SUCCESS
}

fn print_hex_id(bytes: &[u8; 32]) {
    uefi::print!("[ID]  Node Fingerprint: ");
    for b in &bytes[..8] {
        uefi::print!("{:02x}", b);
    }
    println!("");
}
