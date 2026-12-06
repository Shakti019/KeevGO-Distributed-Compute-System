pub mod gpu;
pub mod usb_audio;
pub mod wifi;

use crate::hw::pci::PciDeviceInfo;

pub struct PeripheralSuite {
    pub gpu: gpu::GpuProbe,
    pub wifi: wifi::WifiProbe,
    pub usb_audio: usb_audio::UsbAudioProbe,
}

pub fn probe_peripherals(devs: &[PciDeviceInfo]) -> PeripheralSuite {
    PeripheralSuite {
        gpu: gpu::probe_gpu(devs),
        wifi: wifi::probe_wifi(devs),
        usb_audio: usb_audio::probe_usb_and_audio(devs),
    }
}
