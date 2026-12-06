pub mod ec_sensors;
pub mod platform;
pub mod smbus_i2c;

use crate::hw::pci::PciDeviceInfo;

pub struct SensorSuite {
    pub ec: ec_sensors::EcSensorTelemetry,
    pub smbus: smbus_i2c::SmbusTelemetry,
    pub platform: platform::PlatformProbe,
}

pub fn probe_all_sensors(ec_present: bool, smbios_mfg: &str, devs: &[PciDeviceInfo]) -> SensorSuite {
    SensorSuite {
        ec: ec_sensors::probe_ec_sensors(ec_present, smbios_mfg),
        smbus: smbus_i2c::probe_smbus_sensors(devs),
        platform: platform::probe_platform_devices(devs),
    }
}
