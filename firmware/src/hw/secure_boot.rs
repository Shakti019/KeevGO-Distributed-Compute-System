//! UEFI Secure Boot & SetupMode State Probe
use uefi::cstr16;
use uefi::runtime::{self, VariableVendor};

pub struct SecureBootState {
    pub secure_boot_enabled: bool,
    pub setup_mode: bool,
}

pub fn probe_secure_boot() -> SecureBootState {
    let mut buf = [0u8; 4];
    let sb = runtime::get_variable(cstr16!("SecureBoot"), &VariableVendor::GLOBAL_VARIABLE, &mut buf)
        .map(|(data, _)| !data.is_empty() && data[0] == 1)
        .unwrap_or(false);

    let mut sm_buf = [0u8; 4];
    let sm = runtime::get_variable(cstr16!("SetupMode"), &VariableVendor::GLOBAL_VARIABLE, &mut sm_buf)
        .map(|(data, _)| !data.is_empty() && data[0] == 1)
        .unwrap_or(false);

    SecureBootState {
        secure_boot_enabled: sb,
        setup_mode: sm,
    }
}
