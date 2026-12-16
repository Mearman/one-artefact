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
    const OLDEST_MINOR: u32 = 8;
    const NEWEST_MINOR: u32 = 99;

    use super::*;
    use std::ptr::null;

    extern "system" {
        fn GetModuleHandleA(name: *const c_char) -> *mut c_void;
        fn GetProcAddress(module: *mut c_void, name: *const c_char) -> *mut c_void;
    }

    pub unsafe fn lookup(name: &CStr) -> *mut c_void {
        // The host executable first: node.exe exports Node-API. Then the interpreter library already loaded in this process, which exports the stable ABI functions. It is found by name among the loaded modules and never loaded from the search path, so a different installation's library on PATH cannot be picked up, and a host with no interpreter fails to resolve instead of loading one.
        let executable = GetModuleHandleA(null());
        let found = GetProcAddress(executable, name.as_ptr());
        if !found.is_null() {
            return found;
        }
        // The versioned library is looked up and python3.dll is not, because python3.dll is only a forwarder and is not loaded unless something linked it, while the versioned library always is. The range is every minor version from the oldest supported to a bound far above any that exists; a Python outside it fails to import with a message saying so.
        for minor in OLDEST_MINOR..=NEWEST_MINOR {
            let library = format!("python3{minor}.dll\0");
            let module = GetModuleHandleA(library.as_ptr() as *const c_char);
            if !module.is_null() {
                return GetProcAddress(module, name.as_ptr());
            }
        }
        std::ptr::null_mut()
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
