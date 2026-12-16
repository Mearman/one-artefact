//! Run-time resolution of host functions.
//!
//! The module links against neither Python nor Node. Each host function is looked up by name in the process that imported the module, so the same file loads in any host and a missing symbol is a reportable condition instead of a failed load.

use std::ffi::{c_char, c_void, CStr};

#[cfg(unix)]
mod platform {
    use super::*;

    #[cfg_attr(target_os = "linux", link(name = "dl"))]
    extern "C" {
        fn dlsym(handle: *mut c_void, symbol: *const c_char) -> *mut c_void;
    }

    // RTLD_DEFAULT searches the global scope of the process: the executable and everything it loaded globally.
    #[cfg(target_os = "macos")]
    const RTLD_DEFAULT: *mut c_void = -2isize as *mut c_void;
    #[cfg(not(target_os = "macos"))]
    const RTLD_DEFAULT: *mut c_void = std::ptr::null_mut();

    pub unsafe fn lookup(name: &CStr) -> *mut c_void {
        dlsym(RTLD_DEFAULT, name.as_ptr())
    }
}

#[cfg(windows)]
mod platform {
    use super::*;
    use std::ptr::null;

    extern "system" {
        fn GetModuleHandleA(name: *const c_char) -> *mut c_void;
        fn LoadLibraryA(name: *const c_char) -> *mut c_void;
        fn GetProcAddress(module: *mut c_void, name: *const c_char) -> *mut c_void;
    }

    pub unsafe fn lookup(name: &CStr) -> *mut c_void {
        // The host executable first: node.exe exports Node-API. Then the Python stable ABI library, which forwards to the interpreter already in the process.
        let executable = GetModuleHandleA(null());
        let found = GetProcAddress(executable, name.as_ptr());
        if !found.is_null() {
            return found;
        }
        let python = LoadLibraryA(c"python3.dll".as_ptr());
        if python.is_null() {
            return std::ptr::null_mut();
        }
        GetProcAddress(python, name.as_ptr())
    }
}

/// Looks up a host function and reinterprets it as `F`, which must be an `extern "C"` function pointer type.
///
/// # Safety
/// `F` must be the exact signature of the named function.
pub unsafe fn function<F: Copy>(name: &CStr) -> Option<F> {
    assert_eq!(std::mem::size_of::<F>(), std::mem::size_of::<*mut c_void>());
    let address = platform::lookup(name);
    if address.is_null() {
        None
    } else {
        Some(std::mem::transmute_copy::<*mut c_void, F>(&address))
    }
}

/// Looks up a host data symbol and returns its address.
pub unsafe fn data(name: &CStr) -> Option<*mut c_void> {
    let address = platform::lookup(name);
    if address.is_null() {
        None
    } else {
        Some(address)
    }
}
