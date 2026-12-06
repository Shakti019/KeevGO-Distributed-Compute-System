use core::arch::x86_64::_rdrand64_step;
use sha2::{Digest, Sha256};

pub struct SecurityProbe {
    pub rdrand_ok: bool,
    pub tpm2_present: bool,
    pub tpm2_vid_did: u32,
    pub node_hash: [u8; 32],
}

pub fn probe_security_and_hash(cpu_brand: &[u8]) -> SecurityProbe {
    let mut seed = [0u8; 32];
    let mut v: u64 = 0;
    let rdrand_ok = unsafe { _rdrand64_step(&mut v) } == 1;
    if rdrand_ok {
        seed[..8].copy_from_slice(&v.to_le_bytes());
    }

    // Probe standard TPM 2.0 MMIO VID/DID register at 0xFED40F00
    let tpm_vid_did = unsafe { core::ptr::read_volatile(0xFED4_0F00usize as *const u32) };
    let tpm2_present = tpm_vid_did != 0xFFFF_FFFF && tpm_vid_did != 0;

    let mut hasher = Sha256::new();
    hasher.update(cpu_brand);
    hasher.update(tpm_vid_did.to_le_bytes());
    hasher.update(&seed[..8]);
    let digest = hasher.finalize();
    let mut node_hash = [0u8; 32];
    node_hash.copy_from_slice(&digest);

    SecurityProbe {
        rdrand_ok,
        tpm2_present,
        tpm2_vid_did: tpm_vid_did,
        node_hash,
    }
}
