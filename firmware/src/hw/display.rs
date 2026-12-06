use uefi::boot;
use uefi::proto::console::gop::GraphicsOutput;

pub struct DisplayProbe {
    pub present: bool,
    pub width: usize,
    pub height: usize,
    pub stride: usize,
    pub fb_base: u64,
    pub fb_size_kb: usize,
}

pub fn probe_display() -> DisplayProbe {
    let Ok(handle) = boot::get_handle_for_protocol::<GraphicsOutput>() else {
        return DisplayProbe {
            present: false,
            width: 0,
            height: 0,
            stride: 0,
            fb_base: 0,
            fb_size_kb: 0,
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
        };
    };

    let info = gop.current_mode_info();
    let (w, h) = info.resolution();
    let stride = info.stride();
    let mut fb = gop.frame_buffer();
    let fb_base = fb.as_mut_ptr() as u64;
    let fb_size_kb = fb.size() / 1024;

    DisplayProbe {
        present: true,
        width: w,
        height: h,
        stride,
        fb_base,
        fb_size_kb,
    }
}
