pub mod apic_timer;
pub mod idt;

use crate::hw::cpu::CpuProbe;

pub struct SiliconSuite {
    pub idt: idt::IdtProbe,
    pub apic: apic_timer::ApicHpetProbe,
}

pub fn probe_silicon(cpu: &CpuProbe, lapic_addr: u64) -> SiliconSuite {
    SiliconSuite {
        idt: idt::probe_idt(),
        apic: apic_timer::probe_apic_hpet_topo(cpu, lapic_addr),
    }
}
