use uefi::boot;
use uefi::proto::console::gop::GraphicsOutput;

pub struct DisplayProbe {
    pub present: bool,
    pub width: usize,
    pub height: usize,
    pub stride: usize,
    pub fb_base: u64,
    pub fb_size_kb: usize,
    pub sample_hash: u64,
    pub sampled_bytes: usize,
}

/// Probes GOP framebuffer & captures a fast strided RGB sample + dirty-frame hash.
pub fn probe_display() -> DisplayProbe {
    let Ok(handle) = boot::get_handle_for_protocol::<GraphicsOutput>() else {
        return DisplayProbe {
            present: false,
            width: 0,
            height: 0,
            stride: 0,
            fb_base: 0,
            fb_size_kb: 0,
            sample_hash: 0,
            sampled_bytes: 0,
        };
    };

    let Ok(mut gop) = boot::open_protocol_exclusive::<GraphicsOutput>(handle) else {
        return DisplayProbe {
            present: false,
            width: 0,
            height: 0,
            stride: 0,
            fb_base: 0,
            fb_size_kb: 0,
            sample_hash: 0,
            sampled_bytes: 0,
        };
    };

    let info = gop.current_mode_info();
    let (w, h) = info.resolution();
    let stride = info.stride();
    let mut fb = gop.frame_buffer();
    let fb_ptr = fb.as_mut_ptr();
    let fb_base = fb_ptr as u64;
    let fb_bytes = fb.size();

    // Fast strided 8x8 downsampled FNV-1a dirty-frame hash directly from linear framebuffer
    let mut hash: u64 = 0xcbf29ce484222325;
    let mut sampled: usize = 0;
    let step_y = (h / 100).max(1);
    let step_x = (w / 160).max(1);
    for y in (0..h).step_by(step_y) {
        for x in (0..w).step_by(step_x) {
            let byte_off = (y * stride + x) * 4;
            if byte_off + 3 < fb_bytes {
                let px = unsafe { core::ptr::read_volatile(fb_ptr.add(byte_off) as *const u32) };
                hash ^= px as u64;
                hash = hash.wrapping_mul(0x100000001b3);
                sampled += 3;
            }
        }
    }

    DisplayProbe {
        present: true,
        width: w,
        height: h,
        stride,
        fb_base,
        fb_size_kb: fb_bytes / 1024,
        sample_hash: hash,
        sampled_bytes: sampled,
    }
}
