use uefi::boot;
use uefi::proto::console::pointer::Pointer;
use uefi::proto::console::text::Input;

pub struct InputProbe {
    pub keyboard_ready: bool,
    pub pointer_ready: bool,
}

pub fn probe_input() -> InputProbe {
    let kb = boot::get_handle_for_protocol::<Input>().is_ok();
    let ptr = boot::get_handle_for_protocol::<Pointer>().is_ok();
    InputProbe {
        keyboard_ready: kb,
        pointer_ready: ptr,
    }
}
