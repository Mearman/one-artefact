//! The portable build of the core, compiled to wasm.
//!
//! The ABI is four functions over linear memory. The host allocates, writes the encoded arguments, calls, reads the response and frees both buffers. The wasm instance is single-threaded, so the response length is returned through a second call instead of an out-pointer.
//!
//! Every buffer handed to the host is a boxed slice, so its capacity equals its length and `oa_free` needs only the pointer and the length.

use std::sync::atomic::{AtomicUsize, Ordering};

static RESULT_LEN: AtomicUsize = AtomicUsize::new(0);

fn leak(buffer: Vec<u8>) -> *mut u8 {
    Box::into_raw(buffer.into_boxed_slice()) as *mut u8
}

/// Allocates `len` zeroed bytes of linear memory for the host to fill.
#[no_mangle]
pub extern "C" fn oa_alloc(len: usize) -> *mut u8 {
    leak(vec![0u8; len])
}

/// Frees a buffer returned by `oa_alloc` or `oa_call`.
///
/// # Safety
/// `ptr` and `len` must be exactly a pointer and length previously returned by this module and not yet freed.
#[no_mangle]
pub unsafe extern "C" fn oa_free(ptr: *mut u8, len: usize) {
    drop(Box::from_raw(std::ptr::slice_from_raw_parts_mut(ptr, len)));
}

/// Handles one request and returns a pointer to the response, whose length is read with `oa_result_len`.
///
/// # Safety
/// `input` must point to `input_len` readable bytes.
#[no_mangle]
pub unsafe extern "C" fn oa_call(op: u32, input: *const u8, input_len: usize) -> *mut u8 {
    let request = std::slice::from_raw_parts(input, input_len);
    let response = oa_core::handle(op, request);
    RESULT_LEN.store(response.len(), Ordering::Relaxed);
    leak(response)
}

/// The length in bytes of the response returned by the latest `oa_call`.
#[no_mangle]
pub extern "C" fn oa_result_len() -> usize {
    RESULT_LEN.load(Ordering::Relaxed)
}
