use chacha20poly1305::{
    aead::{Aead, KeyInit},
    ChaCha20Poly1305, Nonce,
};
use core::arch::x86_64::_rdrand64_step;
use sha2::{Digest, Sha256};

pub struct SecurityProbe {
    pub rdrand_ok: bool,
    pub tpm2_present: bool,
    pub tpm2_vid_did: u32,
    pub aead_verified: bool,
    pub node_hash: [u8; 32],
}

pub fn probe_security_and_hash(cpu_brand: &[u8]) -> SecurityProbe {
    let mut seed = [0u8; 32];
    let mut rdrand_ok = false;
    for chunk in seed.chunks_exact_mut(8) {
        let mut v: u64 = 0;
        if unsafe { _rdrand64_step(&mut v) } == 1 {
            rdrand_ok = true;
            chunk.copy_from_slice(&v.to_le_bytes());
        }
    }

    // Probe standard TPM 2.0 MMIO VID/DID register at 0xFED40F00
    let tpm_vid_did = unsafe { core::ptr::read_volatile(0xFED4_0F00usize as *const u32) };
    let tpm2_present = tpm_vid_did != 0xFFFF_FFFF && tpm_vid_did != 0;

    let mut hasher = Sha256::new();
    hasher.update(cpu_brand);
    hasher.update(tpm_vid_did.to_le_bytes());
    hasher.update(&seed);
    let digest = hasher.finalize();
    let mut node_hash = [0u8; 32];
    node_hash.copy_from_slice(&digest);

    // Self-test hardware-seeded ChaCha20-Poly1305 AEAD encryption + tag verification
    let cipher = ChaCha20Poly1305::new((&node_hash).into());
    let nonce = Nonce::from_slice(&seed[..12]);
    let msg = b"KEEVGO_HW_AEAD_OK";
    let aead_verified = match cipher.encrypt(nonce, msg.as_ref()) {
        Ok(ct) => match cipher.decrypt(nonce, ct.as_ref()) {
            Ok(pt) => pt.as_slice() == msg,
            Err(_) => false,
        },
        Err(_) => false,
    };

    SecurityProbe {
        rdrand_ok,
        tpm2_present,
        tpm2_vid_did: tpm_vid_did,
        aead_verified,
        node_hash,
    }
}
