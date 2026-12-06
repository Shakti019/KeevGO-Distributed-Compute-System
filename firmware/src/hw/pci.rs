use core::arch::asm;

#[derive(Clone, Copy)]
pub struct PciDeviceInfo {
    pub bus: u8,
    pub dev: u8,
    pub func: u8,
    pub vendor_id: u16,
    pub device_id: u16,
    pub class_code: u8,
    pub subclass: u8,
}

pub unsafe fn pci_read32(bus: u8, dev: u8, func: u8, offset: u8) -> u32 {
    let addr: u32 = (1 << 31)
        | ((bus as u32) << 16)
        | ((dev as u32) << 11)
        | ((func as u32) << 8)
        | ((offset as u32) & 0xFC);
    let out_val: u32;
    asm!("out dx, eax", in("dx") 0x0CF8u16, in("eax") addr, options(nomem, nostack, preserves_flags));
    asm!("in eax, dx", in("dx") 0x0CFCu16, out("eax") out_val, options(nomem, nostack, preserves_flags));
    out_val
}

pub fn scan_pci_bus(out: &mut [PciDeviceInfo]) -> usize {
    let mut count = 0usize;
    for bus in 0u8..8u8 {
        for dev in 0u8..32u8 {
            let v_d = unsafe { pci_read32(bus, dev, 0, 0x00) };
            let vendor = (v_d & 0xFFFF) as u16;
            if vendor == 0xFFFF {
                continue;
            }
            let device = ((v_d >> 16) & 0xFFFF) as u16;
            let class_reg = unsafe { pci_read32(bus, dev, 0, 0x08) };
            let class_code = ((class_reg >> 24) & 0xFF) as u8;
            let subclass = ((class_reg >> 16) & 0xFF) as u8;

            if count < out.len() {
                out[count] = PciDeviceInfo {
                    bus,
                    dev,
                    func: 0,
                    vendor_id: vendor,
                    device_id: device,
                    class_code,
                    subclass,
                };
                count += 1;
            }
        }
    }
    count
}

pub fn describe_class(class_code: u8, subclass: u8) -> &'static str {
    match (class_code, subclass) {
        (0x01, 0x08) => "NVMe Storage Controller",
        (0x01, _) => "Storage Controller",
        (0x02, 0x00) => "Ethernet NIC",
        (0x02, 0x80) => "Wireless NIC",
        (0x03, _) => "Display / GPU",
        (0x04, 0x03) => "HDA Audio Controller",
        (0x06, 0x00) => "Host Bridge",
        (0x06, _) => "PCI Bridge",
        (0x0C, 0x03) => "USB Controller",
        (0x0C, 0x05) => "SMBus Controller",
        _ => "PCIe Device",
    }
}
