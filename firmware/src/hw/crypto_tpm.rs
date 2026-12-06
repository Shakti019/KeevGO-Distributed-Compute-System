use crate::hw::ed25519::verify_ed25519;
use chacha20poly1305::{
    aead::{Aead, KeyInit},
    ChaCha20Poly1305, Nonce,
};
use core::arch::x86_64::_rdrand64_step;
use sha2::{Digest, Sha256};

const TPM_CRB_BASE: usize = 0xFED4_0000;
const TPM_LOC_STATE: usize = TPM_CRB_BASE + 0x0000;
const TPM_LOC_CTRL: usize = TPM_CRB_BASE + 0x0008;
const TPM_INTF_ID: usize = TPM_CRB_BASE + 0x0030;
const TPM_CRB_CTRL_REQ: usize = TPM_CRB_BASE + 0x0040;
const TPM_CRB_CTRL_STS: usize = TPM_CRB_BASE + 0x0044;
const TPM_CRB_CTRL_START: usize = TPM_CRB_BASE + 0x004C;
const TPM_CRB_CMD_BASE: usize = TPM_CRB_BASE + 0x0080;

pub struct SecurityProbe {
    pub rdrand_ok: bool,
    pub tpm2_present: bool,
    pub tpm2_crb_ready: bool,
    pub tpm2_vid_did: u32,
    pub tpm2_hw_rng_ok: bool,
    pub aead_verified: bool,
    pub ed25519_verified: bool,
    pub node_hash: [u8; 32],
}

/// Builds a TPM2_GetRandom(16 bytes) command buffer (TPM_ST_NO_SESSIONS = 0x8001, CC = 0x0000017B).
pub fn build_tpm2_get_random_cmd(bytes_requested: u16) -> [u8; 12] {
    let mut cmd = [0u8; 12];
    cmd[0..2].copy_from_slice(&0x8001u16.to_be_bytes());
    cmd[2..6].copy_from_slice(&12u32.to_be_bytes());
    cmd[6..10].copy_from_slice(&0x0000_017Bu32.to_be_bytes());
    cmd[10..12].copy_from_slice(&bytes_requested.to_be_bytes());
    cmd
}

/// Builds a TPM2_PCR_Extend command header for SHA-256 PCR index.
pub fn build_tpm2_pcr_extend_header(pcr_index: u32, digest: &[u8; 32]) -> [u8; 65] {
    let mut cmd = [0u8; 65];
    // TPM_ST_SESSIONS (0x8002), total size = 65, CC = TPM2_CC_PCR_Extend (0x00000182)
    cmd[0..2].copy_from_slice(&0x8002u16.to_be_bytes());
    cmd[2..6].copy_from_slice(&65u32.to_be_bytes());
    cmd[6..10].copy_from_slice(&0x0000_0182u32.to_be_bytes());
    cmd[10..14].copy_from_slice(&pcr_index.to_be_bytes());
    // Auth size = 9 (empty password session TPM_RS_PW = 0x40000009)
    cmd[14..18].copy_from_slice(&9u32.to_be_bytes());
    cmd[18..22].copy_from_slice(&0x4000_0009u32.to_be_bytes());
    // TPML_DIGEST_VALUES count = 1, alg = SHA256 (0x000B)
    cmd[27..31].copy_from_slice(&1u32.to_be_bytes());
    cmd[31..33].copy_from_slice(&0x000Bu16.to_be_bytes());
    cmd[33..65].copy_from_slice(digest);
    cmd
}

/// Builds a TPM2_Create (0x00000153) seal command header for sealing a 32-byte secret to SRK.
pub fn build_tpm2_seal_cmd(parent_handle: u32, secret: &[u8; 32]) -> [u8; 64] {
    let mut cmd = [0u8; 64];
    cmd[0..2].copy_from_slice(&0x8002u16.to_be_bytes());
    cmd[2..6].copy_from_slice(&64u32.to_be_bytes());
    cmd[6..10].copy_from_slice(&0x0000_0153u32.to_be_bytes());
    cmd[10..14].copy_from_slice(&parent_handle.to_be_bytes());
    // Empty password session (TPM_RS_PW = 0x40000009)
    cmd[14..18].copy_from_slice(&9u32.to_be_bytes());
    cmd[18..22].copy_from_slice(&0x4000_0009u32.to_be_bytes());
    cmd[32..64].copy_from_slice(secret);
    cmd
}

/// Builds a TPM2_Unseal (0x0000015E) command packet for a sealed object handle.
pub fn build_tpm2_unseal_cmd(item_handle: u32) -> [u8; 27] {
    let mut cmd = [0u8; 27];
    cmd[0..2].copy_from_slice(&0x8002u16.to_be_bytes());
    cmd[2..6].copy_from_slice(&27u32.to_be_bytes());
    cmd[6..10].copy_from_slice(&0x0000_015Eu32.to_be_bytes());
    cmd[10..14].copy_from_slice(&item_handle.to_be_bytes());
    cmd[14..18].copy_from_slice(&9u32.to_be_bytes());
    cmd[18..22].copy_from_slice(&0x4000_0009u32.to_be_bytes());
    cmd
}

/// Submits any raw TPM 2.0 CRB command buffer at 0xFED40000 with bounded timeouts.
pub fn submit_tpm2_crb_cmd(cmd: &[u8]) -> bool {
    let intf_id = unsafe { core::ptr::read_volatile(TPM_INTF_ID as *const u32) };
    // InterfaceType [3:0] == 0x1 indicates CRB
    if (intf_id & 0x0F) != 0x01 || cmd.len() < 10 || cmd.len() > 2048 {
        return false;
    }

    // Request Locality 0
    unsafe { core::ptr::write_volatile(TPM_LOC_CTRL as *mut u32, 0x01) };
    let mut loc_ok = false;
    for _ in 0..4096 {
        let st = unsafe { core::ptr::read_volatile(TPM_LOC_STATE as *const u32) };
        if (st & 0x02) != 0 {
            loc_ok = true;
            break;
        }
        core::hint::spin_loop();
    }
    if !loc_ok {
        return false;
    }

    // Wake CRB from Idle
    unsafe { core::ptr::write_volatile(TPM_CRB_CTRL_REQ as *mut u32, 0x01) };
    for _ in 0..4096 {
        let sts = unsafe { core::ptr::read_volatile(TPM_CRB_CTRL_STS as *const u32) };
        if (sts & 0x02) == 0 {
            break;
        }
        core::hint::spin_loop();
    }

    for (i, &b) in cmd.iter().enumerate() {
        unsafe { core::ptr::write_volatile((TPM_CRB_CMD_BASE + i) as *mut u8, b) };
    }
    unsafe { core::ptr::write_volatile(TPM_CRB_CTRL_START as *mut u32, 0x01) };

    for _ in 0..20_000 {
        let start = unsafe { core::ptr::read_volatile(TPM_CRB_CTRL_START as *const u32) };
        if (start & 0x01) == 0 {
            // Read response code at offset 6..10
            let mut rc = [0u8; 4];
            for (i, slot) in rc.iter_mut().enumerate() {
                *slot = unsafe { core::ptr::read_volatile((TPM_CRB_CMD_BASE + 6 + i) as *const u8) };
            }
            return u32::from_be_bytes(rc) == 0;
        }
        core::hint::spin_loop();
    }
    false
}

/// Extends a TPM 2.0 PCR with a SHA-256 measurement digest via CRB.
pub fn tpm2_extend_node_pcr(pcr_index: u32, digest: &[u8; 32]) -> bool {
    let cmd = build_tpm2_pcr_extend_header(pcr_index, digest);
    submit_tpm2_crb_cmd(&cmd)
}

fn submit_tpm2_crb_get_random() -> bool {
    let cmd = build_tpm2_get_random_cmd(16);
    submit_tpm2_crb_cmd(&cmd)
}

/// Verifies an Ed25519 firmware or OTA payload signature against a 32-byte public key.
pub fn verify_firmware_signature(payload: &[u8], pubkey_bytes: &[u8; 32], sig_bytes: &[u8; 64]) -> bool {
    verify_ed25519(payload, pubkey_bytes, sig_bytes)
}

/// RFC 8032 Section 7.1 Test Vector 1 self-test for Ed25519 verification engine.
fn self_test_ed25519() -> bool {
    const PUBKEY: [u8; 32] = [
        0xd7, 0x5a, 0x98, 0x01, 0x82, 0xb1, 0x0a, 0xb7,
        0xd5, 0x4b, 0xfe, 0xd3, 0xc9, 0x64, 0x07, 0x3a,
        0x0e, 0xe1, 0x72, 0xf3, 0xda, 0xa6, 0x23, 0x25,
        0xaf, 0x02, 0x1a, 0x68, 0xf7, 0x07, 0x51, 0x1a,
    ];
    const SIG: [u8; 64] = [
        0xe5, 0x56, 0x43, 0x00, 0xc3, 0x60, 0xac, 0x72,
        0x90, 0x86, 0xe2, 0xcc, 0x80, 0x6e, 0x82, 0x8a,
        0x84, 0x87, 0x7f, 0x1e, 0xb8, 0xe5, 0xd9, 0x74,
        0xd8, 0x73, 0xe0, 0x65, 0x22, 0x49, 0x01, 0x55,
        0x5f, 0xb8, 0x82, 0x15, 0x90, 0xa3, 0x3b, 0xac,
        0xc6, 0x1e, 0x39, 0x70, 0x1c, 0xf9, 0xb4, 0x6b,
        0xd2, 0x5b, 0xf5, 0xf0, 0x59, 0x5b, 0xbe, 0x24,
        0x65, 0x51, 0x41, 0x43, 0x8e, 0x7a, 0x10, 0x0b,
    ];
    verify_firmware_signature(&[], &PUBKEY, &SIG)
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
    let tpm2_crb_ready = if tpm2_present {
        let intf_id = unsafe { core::ptr::read_volatile(TPM_INTF_ID as *const u32) };
        (intf_id & 0x0F) == 0x01
    } else {
        false
    };
    let tpm2_hw_rng_ok = if tpm2_crb_ready {
        submit_tpm2_crb_get_random()
    } else {
        false
    };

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

    let ed25519_verified = self_test_ed25519();

    SecurityProbe {
        rdrand_ok,
        tpm2_present,
        tpm2_crb_ready,
        tpm2_vid_did: tpm_vid_did,
        tpm2_hw_rng_ok,
        aead_verified,
        ed25519_verified,
        node_hash,
    }
}
