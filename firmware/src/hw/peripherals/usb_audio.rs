use crate::hw::pci::{pci_read32, PciDeviceInfo};

pub struct UsbAudioProbe {
    pub xhci_present: bool,
    pub xhci_version: u16,
    pub xhci_max_ports: u8,
    pub xhci_max_slots: u8,
    pub hda_present: bool,
    pub hda_version_maj: u8,
    pub hda_version_min: u8,
    pub hda_codec_mask: u16,
}

fn read_bar64(d: &PciDeviceInfo) -> u64 {
    let bar0_lo = unsafe { pci_read32(d.bus, d.dev, d.func, 0x10) };
    if (bar0_lo & 0x01) != 0 {
        return 0;
    }
    let bar0_hi = unsafe { pci_read32(d.bus, d.dev, d.func, 0x14) };
    let is_64bit = ((bar0_lo >> 1) & 0x03) == 0x02;
    let base_lo = (bar0_lo & 0xFFFF_FFF0) as u64;
    if is_64bit {
        base_lo | ((bar0_hi as u64) << 32)
    } else {
        base_lo
    }
}

/// Probes USB xHCI Host Controllers (0x0C:0x03) and Intel HDA Audio Codecs (0x04:0x03).
pub fn probe_usb_and_audio(devs: &[PciDeviceInfo]) -> UsbAudioProbe {
    let mut out = UsbAudioProbe {
        xhci_present: false,
        xhci_version: 0,
        xhci_max_ports: 0,
        xhci_max_slots: 0,
        hda_present: false,
        hda_version_maj: 0,
        hda_version_min: 0,
        hda_codec_mask: 0,
    };

    for d in devs {
        if d.class_code == 0x0C && d.subclass == 0x03 && !out.xhci_present {
            let class_reg = unsafe { pci_read32(d.bus, d.dev, d.func, 0x08) };
            let prog_if = ((class_reg >> 8) & 0xFF) as u8;
            let bar0 = read_bar64(d);
            if prog_if == 0x30 && bar0 != 0 && bar0 != 0xFFFF_FFFF_FFFF_FFF0 {
                let cap0 = unsafe { core::ptr::read_volatile(bar0 as *const u32) };
                let hcsparams1 = unsafe { core::ptr::read_volatile((bar0 + 0x04) as *const u32) };
                out.xhci_present = true;
                out.xhci_version = ((cap0 >> 16) & 0xFFFF) as u16;
                out.xhci_max_slots = (hcsparams1 & 0xFF) as u8;
                out.xhci_max_ports = ((hcsparams1 >> 24) & 0xFF) as u8;
            }
        } else if d.class_code == 0x04 && d.subclass == 0x03 && !out.hda_present {
            let bar0 = read_bar64(d);
            if bar0 != 0 && bar0 != 0xFFFF_FFFF_FFFF_FFF0 {
                let gcap_vmaj_vmin = unsafe { core::ptr::read_volatile(bar0 as *const u32) };
                let statests = unsafe { core::ptr::read_volatile((bar0 + 0x0E) as *const u16) };
                out.hda_present = true;
                out.hda_version_min = ((gcap_vmaj_vmin >> 16) & 0xFF) as u8;
                out.hda_version_maj = ((gcap_vmaj_vmin >> 24) & 0xFF) as u8;
                out.hda_codec_mask = statests & 0x7FFF;
            }
        }
    }

    out
}
