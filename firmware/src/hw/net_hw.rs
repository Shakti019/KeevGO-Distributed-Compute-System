//! Native NIC, Bluetooth HCI & Cellular WWAN PCIe/USB Hardware Classifier
use crate::hw::pci::PciDeviceInfo;

pub struct NetHwProbe {
    pub wired_nic_driver: &'static str,
    pub wired_vendor_id: u16,
    pub wired_device_id: u16,
    pub bluetooth_hci: bool,
    pub cellular_wwan: bool,
}

pub fn probe_network_hardware(devs: &[PciDeviceInfo]) -> NetHwProbe {
    let mut out = NetHwProbe {
        wired_nic_driver: "None",
        wired_vendor_id: 0,
        wired_device_id: 0,
        bluetooth_hci: false,
        cellular_wwan: false,
    };

    for d in devs {
        if d.class_code == 0x02 && d.subclass == 0x00 && out.wired_vendor_id == 0 {
            out.wired_vendor_id = d.vendor_id;
            out.wired_device_id = d.device_id;
            out.wired_nic_driver = match d.vendor_id {
                0x8086 => "Intel e1000e/igb/ixgbe",
                0x10EC => "Realtek r8168/r8125",
                0x14E4 => "Broadcom tg3/bnxt",
                0x1AF4 => "VirtIO-Net",
                _ => "Generic PCIe NIC",
            };
        } else if d.class_code == 0x0D && d.subclass == 0x11 {
            out.bluetooth_hci = true;
        } else if d.class_code == 0x0D && (d.subclass == 0x40 || d.subclass == 0x00) {
            out.cellular_wwan = true;
        }
    }

    out
}
