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

    // 0. System Brand (SMBIOS), RTC Clock, Watchdog & Secure Boot State
    let sys = hw::smbios::probe_smbios();
    let mfg = str::from_utf8(&sys.manufacturer[..sys.manufacturer_len]).unwrap_or("Generic");
    let prod = str::from_utf8(&sys.product_name[..sys.product_len]).unwrap_or("x86_64 PC");
    let bios = str::from_utf8(&sys.bios_vendor[..sys.bios_len]).unwrap_or("UEFI");
    let rtc = hw::power_rtc::probe_rtc_time();
    let wdog = hw::watchdog::configure_watchdog(120);
    let sb = hw::secure_boot::probe_secure_boot();
    println!(
        "[SYS]  Arch={} | Brand={} | Model={} | BIOS={} | SMBIOS={}.{}",
        hw::arch::target_arch_name(), mfg.trim(), prod.trim(), bios.trim(), sys.major_ver, sys.minor_ver
    );
    println!(
        "[RTC]  {:04}-{:02}-{:02} {:02}:{:02}:{:02} (UEFI_RTC={}) | Watchdog={} ({}s) | SecureBoot={} (SetupMode={})",
        rtc.year, rtc.month, rtc.day, rtc.hour, rtc.minute, rtc.second,
        rtc.uefi_rtc_ok, wdog.armed, wdog.timeout_secs, sb.secure_boot_enabled, sb.setup_mode
    );

    // 1. CPU, SIMD & Thermal/Power/Clock MSRs
    let cpu = hw::cpu::probe_cpu();
    let msr = hw::cpu::probe_cpu_msrs(&cpu);
    let vendor_str = str::from_utf8(&cpu.vendor).unwrap_or("Unknown");
    let brand_str = str::from_utf8(&cpu.brand[..cpu.brand_len]).unwrap_or("x86_64 CPU");
    println!("[CPU]  Vendor={} | Brand={}", vendor_str, brand_str);
    println!(
        "[CPU]  Cores={} | AES-NI={} AVX2={} RDRAND={} x2APIC={} | Hypervisor={}",
        cpu.logical_cpus, cpu.has_aes_ni, cpu.has_avx2, cpu.has_rdrand, cpu.has_x2apic, cpu.is_hypervisor
    );
    println!(
        "[MSR]  Supported={} | TempC={:?} | Throttling={} | PkgEnergyUJ={:?} | PerfRatio={:?} | Turbo={}",
        msr.msr_supported, msr.temp_c, msr.thermal_throttling, msr.pkg_energy_uj, msr.perf_ratio, msr.turbo_enabled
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

    // 5. Hardware RDRAND, TPM 2.0 CRB, ChaCha20-Poly1305 AEAD & Ed25519 Verification
    let sec = hw::crypto_tpm::probe_security_and_hash(&cpu.brand[..cpu.brand_len]);
    println!(
        "[SEC]  RDRAND={} | TPM2={} (CRB={}, RNG={}, 0x{:08x}) | AEAD={} | Ed25519={}",
        sec.rdrand_ok,
        sec.tpm2_present,
        sec.tpm2_crb_ready,
        sec.tpm2_hw_rng_ok,
        sec.tpm2_vid_did,
        sec.aead_verified,
        sec.ed25519_verified
    );
    print_hex_id(&sec.node_hash);

    // 6. NVMe MMIO, DMA Queues, Encrypted Block & Universal UEFI BlockIO Storage
    let nvme = hw::nvme::probe_nvme(&devs[..n_devs], &sec.node_hash);
    println!(
        "[DISK] NVMe={} (BAR0=0x{:x}, v{}.{}, Ready={}, DMA_Q={}, DSTRD={}B) | BlockDevs={} | Total={} MB | RawReadOK={} | EncBlockOK={} | OTA_AB={}",
        nvme.present,
        nvme.bar0_phys,
        nvme.version_major,
        nvme.version_minor,
        nvme.ready,
        nvme.dma_queues_allocated,
        nvme.doorbell_stride_bytes,
        nvme.block_devices,
        nvme.total_storage_mb,
        nvme.raw_read_ok,
        nvme.encrypted_block_ok,
        nvme.ota_ab_ready
    );

    // 7. SMBus/I2C, Brand-Aware EC & Platform Sensors + Silicon/IOMMU/Buses/ExtStorage
    let sens = hw::sensors::probe_all_sensors(acpi.ec_present, mfg.trim(), &devs[..n_devs]);
    let sil = hw::silicon::probe_silicon(&cpu, acpi.lapic_addr);
    let iommu = hw::mem_iommu::probe_mem_and_iommu();
    let st_ext = hw::storage_ext::probe_extended_storage(&devs[..n_devs]);
    let buses = hw::buses::probe_buses(&devs[..n_devs]);
    let net_hw = hw::net_hw::probe_network_hardware(&devs[..n_devs]);
    println!(
        "[SIL]  IDT(base=0x{:x}, entries={}) | HPET={} ({}fs) | IOAPIC={} | TSC_kHz={} | VMX/SVM={} | HWP={} | SPEC_CTRL={}",
        sil.idt.base, sil.idt.entries, sil.apic.hpet_present, sil.apic.hpet_period_fs,
        sil.apic.ioapic_id, sil.apic.tsc_khz, sil.apic.vtx_or_svm, sil.apic.hwp_or_cppc, sil.apic.spec_ctrl
    );
    println!(
        "[IO/B] CR3=0x{:x} | DMAR={} IVRS={} SRAT={} | AHCI={} (Ports=0x{:x}) VMD={} SDHCI={} GPT={} ({} parts) | TBT={} COM1={} LPSS_UART={} PCI_Caps={}",
        iommu.cr3_root, iommu.iommu_dmar, iommu.iommu_ivrs, iommu.srat_numa,
        st_ext.ahci_present, st_ext.ahci_ports_impl, st_ext.intel_vmd_present, st_ext.sdhci_present,
        st_ext.gpt_detected, st_ext.gpt_partitions,
        buses.thunderbolt_nhi, buses.serial_com1_ready, buses.pcie_lpss_uart, buses.pcie_cap_count
    );
    println!(
        "[SENS] EC_Active={} (Bat={:?}%, mAh={:?}, AC={:?}, Fan={:?}%/{:?}RPM, Board={:?}C, VRM={:?}C, LidClosed={:?}) | SMBus={} (IO=0x{:x}, Addrs={}, Temp={:?}C, ALS={}, SmartBat={}) | SIO=0x{:04x} I2C_HID={} CSME={} PSP={} | NIC_HW={} BT={} WWAN={}",
        sens.ec.ec_active,
        sens.ec.battery_pct,
        sens.ec.battery_mah,
        sens.ec.ac_online,
        sens.ec.fan_pwm_pct,
        sens.ec.fan_rpm,
        sens.ec.board_temp_c,
        sens.ec.vrm_temp_c,
        sens.ec.lid_closed,
        sens.smbus.controller_found,
        sens.smbus.io_base,
        sens.smbus.responding_addrs,
        sens.smbus.thermistor_temp_c,
        sens.smbus.als_detected,
        sens.smbus.smart_battery_detected,
        sens.platform.superio_chip_id,
        sens.platform.i2c_hid_present,
        sens.platform.intel_csme_heci,
        sens.platform.amd_psp,
        net_hw.wired_nic_driver,
        net_hw.bluetooth_hci,
        net_hw.cellular_wwan
    );

    // 8. Hardware-Specific Peripherals (GPU, Wi-Fi, USB xHCI, HDA Audio)
    let periph = hw::peripherals::probe_peripherals(&devs[..n_devs]);
    println!(
        "[PERI] GPU={} ({} {:04x}:{:04x}, BAR0=0x{:x}, ID=0x{:08x}, Compute={}) | WiFi={} ({} {:04x}:{:04x}, FW_DMA={}) | xHCI={} (v{:04x}, Ports={}, Slots={}, Ring=0x{:x}) | HDA={} (v{}.{}, Codecs=0x{:x}, CORB={})",
        periph.gpu.present,
        hw::peripherals::gpu::vendor_label(periph.gpu.vendor),
        periph.gpu.vendor_id,
        periph.gpu.device_id,
        periph.gpu.bar0_mmio,
        periph.gpu.pmc_boot_id,
        periph.gpu.compute_capable,
        periph.wifi.present,
        periph.wifi.vendor_name,
        periph.wifi.vendor_id,
        periph.wifi.device_id,
        periph.wifi.fw_dma_ready,
        periph.usb_audio.xhci_present,
        periph.usb_audio.xhci_version,
        periph.usb_audio.xhci_max_ports,
        periph.usb_audio.xhci_max_slots,
        periph.usb_audio.xhci_cmd_ring_phys,
        periph.usb_audio.hda_present,
        periph.usb_audio.hda_version_maj,
        periph.usb_audio.hda_version_min,
        periph.usb_audio.hda_codec_mask,
        periph.usb_audio.hda_corb_ready
    );

    // 9. Display Framebuffer (GOP) & Input HID
    let disp = hw::display::probe_display();
    let inp = hw::input::probe_input();
    println!(
        "[DISP] GOP={} ({}x{}, stride={}, FB=0x{:x}, {} KB, FrameHash=0x{:016x}, {}B sampled) | Input(KB={}, Pointer={})",
        disp.present, disp.width, disp.height, disp.stride, disp.fb_base, disp.fb_size_kb,
        disp.sample_hash, disp.sampled_bytes, inp.keyboard_ready, inp.pointer_ready
    );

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
