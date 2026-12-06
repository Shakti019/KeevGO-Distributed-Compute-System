//! Pure no_std RFC 8032 Ed25519 signature verifier using sha2::Sha512.
use sha2::{Digest, Sha512};

#[derive(Clone, Copy, PartialEq, Eq)]
struct Fe([i64; 10]);

impl Fe {
    const ZERO: Self = Self([0; 10]);
    const ONE: Self = Self([1, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
}

// 5x51-bit limb representation over GF(2^255 - 19) for compact, overflow-safe arithmetic.
#[derive(Clone, Copy)]
struct Fe51([u64; 5]);

const MASK51: u64 = (1u64 << 51) - 1;
const P: [u64; 5] = [MASK51 - 18, MASK51, MASK51, MASK51, MASK51];

impl Fe51 {
    const ZERO: Self = Self([0, 0, 0, 0, 0]);
    const ONE: Self = Self([1, 0, 0, 0, 0]);

    // d = -121665 / 121666 mod p
    const D: Self = Self([
        0x0003_4DCA_1359_78A3,
        0x0001_A828_3B15_6EBD,
        0x0005_E7A2_6001_C029,
        0x0007_39C6_63A0_3CBB,
        0x0005_2036_CEE2_B6FF,
    ]);

    // sqrt(-1) mod p = 2^((p-1)/4) mod p
    const SQRT_M1: Self = Self([
        0x0006_1B27_4A0E_A0B0,
        0x0000_D5A5_FC8F_189D,
        0x0007_EF5E_9CBD_0C60,
        0x0007_8595_A680_4C9E,
        0x0002_B832_4804_FC1D,
    ]);

    fn from_bytes(s: &[u8; 32]) -> Self {
        let lo = |a: usize| u64::from_le_bytes(s[a..a + 8].try_into().unwrap());
        let t0 = lo(0) & MASK51;
        let t1 = (lo(6) >> 3) & MASK51;
        let t2 = (lo(12) >> 6) & MASK51;
        let t3 = (lo(19) >> 1) & MASK51;
        let t4 = (lo(24) >> 12) & MASK51;
        Self([t0, t1, t2, t3, t4])
    }

    fn reduce(mut h: [u64; 5]) -> Self {
        for _ in 0..2 {
            let mut c = h[0] >> 51;
            h[0] &= MASK51;
            h[1] += c;
            c = h[1] >> 51;
            h[1] &= MASK51;
            h[2] += c;
            c = h[2] >> 51;
            h[2] &= MASK51;
            h[3] += c;
            c = h[3] >> 51;
            h[3] &= MASK51;
            h[4] += c;
            c = h[4] >> 51;
            h[4] &= MASK51;
            h[0] += c * 19;
        }
        // Conditional subtraction of p
        let mut s = [0u64; 5];
        let mut borrow = 0i64;
        for i in 0..5 {
            let diff = (h[i] as i64) - (P[i] as i64) - borrow;
            if diff < 0 {
                s[i] = (diff + (1i64 << 51)) as u64;
                borrow = 1;
            } else {
                s[i] = diff as u64;
                borrow = 0;
            }
        }
        if borrow == 0 {
            Self(s)
        } else {
            Self(h)
        }
    }

    fn to_bytes(self) -> [u8; 32] {
        let r = Self::reduce(self.0).0;
        let mut out = [0u8; 32];
        let mut acc: u128 = 0;
        let mut bits = 0u32;
        let mut idx = 0usize;
        for limb in r {
            acc |= (limb as u128) << bits;
            bits += 51;
            while bits >= 8 && idx < 32 {
                out[idx] = (acc & 0xFF) as u8;
                acc >>= 8;
                bits -= 8;
                idx += 1;
            }
        }
        if idx < 32 {
            out[idx] = (acc & 0xFF) as u8;
        }
        out
    }

    fn add(self, rhs: Self) -> Self {
        Self::reduce([
            self.0[0] + rhs.0[0],
            self.0[1] + rhs.0[1],
            self.0[2] + rhs.0[2],
            self.0[3] + rhs.0[3],
            self.0[4] + rhs.0[4],
        ])
    }

    fn sub(self, rhs: Self) -> Self {
        // Add 2*p before subtracting
        Self::reduce([
            self.0[0] + (P[0] * 2) - rhs.0[0],
            self.0[1] + (P[1] * 2) - rhs.0[1],
            self.0[2] + (P[2] * 2) - rhs.0[2],
            self.0[3] + (P[3] * 2) - rhs.0[3],
            self.0[4] + (P[4] * 2) - rhs.0[4],
        ])
    }

    fn neg(self) -> Self {
        Self::ZERO.sub(self)
    }

    fn mul(self, rhs: Self) -> Self {
        let a = self.0;
        let b = rhs.0;
        let b1_19 = (b[1] as u128) * 19;
        let b2_19 = (b[2] as u128) * 19;
        let b3_19 = (b[3] as u128) * 19;
        let b4_19 = (b[4] as u128) * 19;

        let t0 = (a[0] as u128) * (b[0] as u128)
            + (a[1] as u128) * b4_19
            + (a[2] as u128) * b3_19
            + (a[3] as u128) * b2_19
            + (a[4] as u128) * b1_19;
        let t1 = (a[0] as u128) * (b[1] as u128)
            + (a[1] as u128) * (b[0] as u128)
            + (a[2] as u128) * b4_19
            + (a[3] as u128) * b3_19
            + (a[4] as u128) * b2_19;
        let t2 = (a[0] as u128) * (b[2] as u128)
            + (a[1] as u128) * (b[1] as u128)
            + (a[2] as u128) * (b[0] as u128)
            + (a[3] as u128) * b4_19
            + (a[4] as u128) * b3_19;
        let t3 = (a[0] as u128) * (b[3] as u128)
            + (a[1] as u128) * (b[2] as u128)
            + (a[2] as u128) * (b[1] as u128)
            + (a[3] as u128) * (b[0] as u128)
            + (a[4] as u128) * b4_19;
        let t4 = (a[0] as u128) * (b[4] as u128)
            + (a[1] as u128) * (b[3] as u128)
            + (a[2] as u128) * (b[2] as u128)
            + (a[3] as u128) * (b[1] as u128)
            + (a[4] as u128) * (b[0] as u128);

        let mut c: u128;
        let mut r0 = (t0 as u64) & MASK51;
        c = t0 >> 51;
        let mut r1 = t1 + c;
        c = r1 >> 51;
        let r1u = (r1 as u64) & MASK51;
        let mut r2 = t2 + c;
        c = r2 >> 51;
        let r2u = (r2 as u64) & MASK51;
        let mut r3 = t3 + c;
        c = r3 >> 51;
        let r3u = (r3 as u64) & MASK51;
        let mut r4 = t4 + c;
        c = r4 >> 51;
        let r4u = (r4 as u64) & MASK51;
        r0 += (c as u64) * 19;
        let _ = (&mut r1, &mut r2, &mut r3, &mut r4);
        Self::reduce([r0, r1u, r2u, r3u, r4u])
    }

    fn sq(self) -> Self {
        self.mul(self)
    }

    fn pow_p_minus_5_div_8(self) -> Self {
        // Exponent (p - 5) / 8 = 2^252 - 3
        let mut res = Self::ONE;
        let mut base = self;
        // 252 bits: bits 2..251 are 1, bit 1 is 0, bit 0 is 1
        for bit in 0..252 {
            if bit != 1 {
                res = res.mul(base);
            }
            base = base.sq();
        }
        res
    }

    fn invert(self) -> Self {
        // x^(p-2) mod p
        let mut exp = [0xFFu8; 32];
        exp[0] = 0xEB; // 255 - 19 - 2 = 235 (0xEB)
        exp[31] = 0x7F;
        let mut res = Self::ONE;
        let mut base = self;
        for byte in exp {
            for b in 0..8 {
                if (byte >> b) & 1 == 1 {
                    res = res.mul(base);
                }
                base = base.sq();
            }
        }
        res
    }
}

#[derive(Clone, Copy)]
struct ExtPoint {
    x: Fe51,
    y: Fe51,
    z: Fe51,
    t: Fe51,
}

impl ExtPoint {
    const IDENTITY: Self = Self {
        x: Fe51::ZERO,
        y: Fe51::ONE,
        z: Fe51::ONE,
        t: Fe51::ZERO,
    };

    // Basepoint B
    fn basepoint() -> Self {
        let bx = Fe51::from_bytes(&[
            0x1a, 0xd5, 0x25, 0x8f, 0x60, 0x2d, 0x56, 0xc9,
            0xb2, 0xa7, 0x25, 0x95, 0x60, 0xc7, 0x2c, 0x69,
            0x5c, 0xdc, 0xd6, 0xfd, 0x31, 0xe2, 0xa4, 0xc0,
            0xfe, 0x53, 0x6e, 0xcd, 0xd3, 0x36, 0x69, 0x21,
        ]);
        let by = Fe51::from_bytes(&[
            0x58, 0x66, 0x66, 0x66, 0x66, 0x66, 0x66, 0x66,
            0x66, 0x66, 0x66, 0x66, 0x66, 0x66, 0x66, 0x66,
            0x66, 0x66, 0x66, 0x66, 0x66, 0x66, 0x66, 0x66,
            0x66, 0x66, 0x66, 0x66, 0x66, 0x66, 0x66, 0x66,
        ]);
        Self {
            x: bx,
            y: by,
            z: Fe51::ONE,
            t: bx.mul(by),
        }
    }

    fn from_bytes(bytes: &[u8; 32]) -> Option<Self> {
        let mut y_bytes = *bytes;
        let x_sign = (y_bytes[31] >> 7) & 1;
        y_bytes[31] &= 0x7F;
        let y = Fe51::from_bytes(&y_bytes);
        if y.to_bytes() != y_bytes {
            return None;
        }
        let y2 = y.sq();
        let u = y2.sub(Fe51::ONE);
        let v = Fe51::D.mul(y2).add(Fe51::ONE);
        let v3 = v.sq().mul(v);
        let v7 = v3.sq().mul(v);
        let mut x = u.mul(v3).mul(u.mul(v7).pow_p_minus_5_div_8());

        let check = v.mul(x.sq());
        if check.to_bytes() != u.to_bytes() {
            x = x.mul(Fe51::SQRT_M1);
            if v.mul(x.sq()).to_bytes() != u.to_bytes() {
                return None;
            }
        }
        let xb = x.to_bytes();
        if (xb[0] & 1) != x_sign {
            if xb == [0u8; 32] {
                return None;
            }
            x = x.neg();
        }
        Some(Self {
            x,
            y,
            z: Fe51::ONE,
            t: x.mul(y),
        })
    }

    fn to_bytes(self) -> [u8; 32] {
        let zi = self.z.invert();
        let x = self.x.mul(zi);
        let y = self.y.mul(zi);
        let mut out = y.to_bytes();
        out[31] |= (x.to_bytes()[0] & 1) << 7;
        out
    }

    fn add(self, q: Self) -> Self {
        let a = self.y.sub(self.x).mul(q.y.sub(q.x));
        let b = self.y.add(self.x).mul(q.y.add(q.x));
        let c = self.t.mul(Fe51::D).mul(q.t).add(self.t.mul(Fe51::D).mul(q.t));
        let d = self.z.mul(q.z).add(self.z.mul(q.z));
        let e = b.sub(a);
        let f = d.sub(c);
        let g = d.add(c);
        let h = b.add(a);
        Self {
            x: e.mul(f),
            y: g.mul(h),
            z: f.mul(g),
            t: e.mul(h),
        }
    }

    fn double(self) -> Self {
        self.add(self)
    }

    fn scalar_mul(self, scalar: &[u8; 32]) -> Self {
        let mut res = Self::IDENTITY;
        let mut base = self;
        for byte in scalar {
            for bit in 0..8 {
                if (byte >> bit) & 1 == 1 {
                    res = res.add(base);
                }
                base = base.double();
            }
        }
        res
    }
}

// Group order L (little-endian)
const L: [u8; 32] = [
    0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58,
    0xd6, 0x9c, 0xf7, 0xa2, 0xde, 0xf9, 0xde, 0x14,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x10,
];

fn scalar_lt_l(s: &[u8; 32]) -> bool {
    for i in (0..32).rev() {
        if s[i] < L[i] {
            return true;
        }
        if s[i] > L[i] {
            return false;
        }
    }
    false
}

/// Reduces a 64-byte SHA-512 hash modulo L into a 32-byte little-endian scalar.
fn reduce_mod_l(hash: &[u8; 64]) -> [u8; 32] {
    // Use 65-byte big-endian division or simple bit-by-bit Barrett/shift-subtract mod L.
    let mut rem = [0u8; 33];
    for i in (0..64).rev() {
        for bit in (0..8).rev() {
            // rem = (rem << 1) | bit
            let mut carry = (hash[i] >> bit) & 1;
            for b in rem.iter_mut() {
                let next_carry = (*b >> 7) & 1;
                *b = (*b << 1) | carry;
                carry = next_carry;
            }
            // if rem >= L { rem -= L }
            let mut ge = rem[32] != 0;
            if !ge {
                ge = !scalar_lt_l(rem[..32].try_into().unwrap());
            }
            if ge {
                let mut borrow = 0u16;
                for j in 0..32 {
                    let diff = (rem[j] as i16) - (L[j] as i16) - (borrow as i16);
                    if diff < 0 {
                        rem[j] = (diff + 256) as u8;
                        borrow = 1;
                    } else {
                        rem[j] = diff as u8;
                        borrow = 0;
                    }
                }
                rem[32] = rem[32].wrapping_sub(borrow as u8);
            }
        }
    }
    rem[..32].try_into().unwrap()
}

/// Verifies an RFC 8032 Ed25519 signature over `msg` with 32-byte `pubkey` and 64-byte `sig`.
pub fn verify_ed25519(msg: &[u8], pubkey: &[u8; 32], sig: &[u8; 64]) -> bool {
    let r_bytes: [u8; 32] = sig[..32].try_into().unwrap();
    let s_bytes: [u8; 32] = sig[32..].try_into().unwrap();
    if !scalar_lt_l(&s_bytes) {
        return false;
    }
    let Some(a_pt) = ExtPoint::from_bytes(pubkey) else {
        return false;
    };
    if ExtPoint::from_bytes(&r_bytes).is_none() {
        return false;
    }

    let mut hasher = Sha512::new();
    hasher.update(&r_bytes);
    hasher.update(pubkey);
    hasher.update(msg);
    let h_digest: [u8; 64] = hasher.finalize().into();
    let k = reduce_mod_l(&h_digest);

    let r_pt = ExtPoint::from_bytes(&r_bytes).unwrap();
    let sb = ExtPoint::basepoint().scalar_mul(&s_bytes);
    let r_plus_ka = r_pt.add(a_pt.scalar_mul(&k));
    sb.to_bytes() == r_plus_ka.to_bytes()
}
