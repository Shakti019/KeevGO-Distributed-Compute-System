pub mod ec_sensors;
pub mod smbus_i2c;

use crate::hw::pci::PciDeviceInfo;

pub struct SensorSuite {
    pub ec: ec_sensors::EcSensorTelemetry,
    pub smbus: smbus_i2c::SmbusTelemetry,
}

pub fn probe_all_sensors(ec_present: bool, devs: &[PciDeviceInfo]) -> SensorSuite {
    SensorSuite {
        ec: ec_sensors::probe_ec_sensors(ec_present),
        smbus: smbus_i2c::probe_smbus_sensors(devs),
    }
}
