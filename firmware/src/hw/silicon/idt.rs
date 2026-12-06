//! Non-destructive Bare-Metal IDT Probe & Exception Gate Descriptor Table
use core::arch::asm;

#[repr(C, packed)]
#[derive(Clone, Copy)]
pub struct Idtr {
    pub limit: u16,
    pub base: u64,
}

#[repr(C, packed)]
#[derive(Clone, Copy)]
pub struct IdtGate64 {
    pub offset_lo: u16,
    pub selector: u16,
    pub ist: u8,
    pub type_attr: u8,
    pub offset_mid: u16,
    pub offset_hi: u32,
    pub zero: u32,
}

pub struct IdtProbe {
    pub base: u64,
    pub limit: u16,
    pub entries: u16,
    pub vectors_covered: [u8; 6], // #DE(0), #UD(6), #DF(8), #GP(13), #PF(14), #NMI(2)
}

/// Reads active UEFI IDTR via `sidt` without disturbing UEFI Boot Services exception handlers.
pub fn probe_idt() -> IdtProbe {
    let mut idtr = Idtr { limit: 0, base: 0 };
    unsafe {
        asm!("sidt [{}]", in(reg) &mut idtr, options(nostack, preserves_flags));
    }
    let entries = if idtr.limit > 0 {
        (idtr.limit as u16 / 16).saturating_add(1)
    } else {
        0
    };
    IdtProbe {
        base: idtr.base,
        limit: idtr.limit,
        entries,
        vectors_covered: [0, 6, 8, 13, 14, 2],
    }
}
