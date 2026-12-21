//! The Node adapter: exposes `call(op, payload[, out])` through Node-API.
//!
//! Node-API is ABI-stable across Node releases, so the same compiled file serves every Node version that provides the functions resolved below.
//!
//! The payload and the output buffer are typed arrays (a Buffer is one) and the call reads the bytes behind the view whatever its element size, for the element types of Int8 up to Float64; a BigInt or Float16 typed array, a DataView or any other value is refused with a TypeError, on every Node release alike. The facades pass only a Uint8Array.
//!
//! With two arguments the response is returned as a new Buffer. With a third argument, a caller-owned Buffer, the response is written into it and its length is returned as a number, so the call makes no JavaScript allocation for the response; a response longer than that buffer is returned as a new ArrayBuffer instead.

use crate::resolve;
use std::ffi::{c_char, c_int, c_void, CStr};
use std::ptr::null_mut;
use std::sync::OnceLock;

type Env = *mut c_void;
type Value = *mut c_void;
type CallbackInfo = *mut c_void;
type Callback = unsafe extern "C" fn(Env, CallbackInfo) -> Value;

struct Api {
    create_function:
        unsafe extern "C" fn(Env, *const c_char, usize, Callback, *mut c_void, *mut Value) -> c_int,
    set_named_property: unsafe extern "C" fn(Env, Value, *const c_char, Value) -> c_int,
    get_cb_info: unsafe extern "C" fn(
        Env,
        CallbackInfo,
        *mut usize,
        *mut Value,
        *mut Value,
        *mut *mut c_void,
    ) -> c_int,
    get_value_double: unsafe extern "C" fn(Env, Value, *mut f64) -> c_int,
    get_typedarray_info: unsafe extern "C" fn(
        Env,
        Value,
        *mut c_int,
        *mut usize,
        *mut *mut c_void,
        *mut Value,
        *mut usize,
    ) -> c_int,
    create_buffer_copy:
        unsafe extern "C" fn(Env, usize, *const c_void, *mut *mut c_void, *mut Value) -> c_int,
    create_uint32: unsafe extern "C" fn(Env, u32, *mut Value) -> c_int,
    create_arraybuffer: unsafe extern "C" fn(Env, usize, *mut *mut c_void, *mut Value) -> c_int,
    throw_type_error: unsafe extern "C" fn(Env, *const c_char, *const c_char) -> c_int,
    throw_range_error: unsafe extern "C" fn(Env, *const c_char, *const c_char) -> c_int,
}

fn api() -> Option<&'static Api> {
    static API: OnceLock<Option<Api>> = OnceLock::new();
    API.get_or_init(|| unsafe {
        Some(Api {
            create_function: resolve::function(c"napi_create_function")?,
            set_named_property: resolve::function(c"napi_set_named_property")?,
            get_cb_info: resolve::function(c"napi_get_cb_info")?,
            get_value_double: resolve::function(c"napi_get_value_double")?,
            get_typedarray_info: resolve::function(c"napi_get_typedarray_info")?,
            create_buffer_copy: resolve::function(c"napi_create_buffer_copy")?,
            create_uint32: resolve::function(c"napi_create_uint32")?,
            create_arraybuffer: resolve::function(c"napi_create_arraybuffer")?,
            throw_type_error: resolve::function(c"napi_throw_type_error")?,
            throw_range_error: resolve::function(c"napi_throw_range_error")?,
        })
    })
    .as_ref()
}

// napi_ok
const OK: c_int = 0;
// NAPI_AUTO_LENGTH
const AUTO_LENGTH: usize = usize::MAX;

/// The size in bytes of one element of each `napi_typedarray_type` that every supported Node reports, indexed by its value: Int8, Uint8, Uint8Clamped, Int16, Uint16, Int32, Uint32, Float32 and Float64. The BigInt and Float16 types are left out because a Node release that predates them leaves the type unwritten while still reporting success, so those views are refused on every host and the call answers alike everywhere.
const ELEMENT_BYTES: [usize; 9] = [1, 1, 1, 2, 2, 4, 4, 4, 8];

/// Reads the bytes behind a typed array (a Buffer is one) of an element type in `ELEMENT_BYTES`, and answers false for anything else.
///
/// `napi_get_typedarray_info` answers an error for a DataView, for an object that only inherits from `Uint8Array` and for a proxy of one. Its `length` counts elements, so the byte count is that times the element size. The type starts outside the enumeration, so a release that does not write it for a typed array it does not know is refused instead of being read as a one-byte type.
unsafe fn buffer_info(
    api: &Api,
    env: Env,
    value: Value,
    data: &mut *mut c_void,
    length: &mut usize,
) -> bool {
    let mut kind: c_int = -1;
    let mut elements: usize = 0;
    let mut arraybuffer: Value = null_mut();
    let mut offset: usize = 0;
    if (api.get_typedarray_info)(
        env,
        value,
        &mut kind,
        &mut elements,
        data,
        &mut arraybuffer,
        &mut offset,
    ) != OK
    {
        return false;
    }
    let Some(size) = usize::try_from(kind)
        .ok()
        .and_then(|index| ELEMENT_BYTES.get(index))
    else {
        return false;
    };
    *length = elements * size;
    true
}

unsafe extern "C" fn node_call(env: Env, info: CallbackInfo) -> Value {
    let Some(api) = api() else { return null_mut() };
    let usage = || {
        (api.throw_type_error)(
            env,
            null_mut::<c_char>() as *const c_char,
            c"call(op: number, payload: TypedArray, out?: TypedArray)".as_ptr(),
        );
        null_mut()
    };
    let mut argc: usize = 3;
    let mut argv: [Value; 3] = [null_mut(); 3];
    if (api.get_cb_info)(
        env,
        info,
        &mut argc,
        argv.as_mut_ptr(),
        null_mut(),
        null_mut(),
    ) != OK
        || !(2..=3).contains(&argc)
    {
        return usage();
    }
    // The operation identifier is an integer in 0..=0x7fffffff, the range the Python module and the facades accept: `napi_get_value_uint32` would read 2^32 as 0 and 1.5 as 1, so the number is read whole and refused when it is not such an integer. A value that is not a number is a TypeError.
    let mut number: f64 = 0.0;
    if (api.get_value_double)(env, argv[0], &mut number) != OK {
        return usage();
    }
    if number.fract() != 0.0 || !(0.0..=f64::from(0x7fff_ffff_u32)).contains(&number) {
        (api.throw_range_error)(
            env,
            std::ptr::null(),
            c"operation identifier out of range".as_ptr(),
        );
        return null_mut();
    }
    let op = number as u32;
    let mut data: *mut c_void = null_mut();
    let mut length: usize = 0;
    if !buffer_info(api, env, argv[1], &mut data, &mut length) {
        return usage();
    }
    let input = if length == 0 {
        &[][..]
    } else {
        std::slice::from_raw_parts(data as *const u8, length)
    };
    // The optional output buffer is resolved before the operation runs, so a bad third argument never runs an operation whose result would then be discarded.
    let mut out_data: *mut c_void = null_mut();
    let mut out_length: usize = 0;
    if argc == 3 && !buffer_info(api, env, argv[2], &mut out_data, &mut out_length) {
        return usage();
    }
    let response = oa_core::handle(op, input);
    let mut result: Value = null_mut();
    if argc == 3 {
        // The length goes back as a 32-bit number, so a response longer than that always takes the ArrayBuffer path.
        if response.len() <= out_length && response.len() <= u32::MAX as usize {
            std::ptr::copy_nonoverlapping(response.as_ptr(), out_data as *mut u8, response.len());
            if (api.create_uint32)(env, response.len() as u32, &mut result) != OK {
                return usage();
            }
        } else {
            let mut data: *mut c_void = null_mut();
            if (api.create_arraybuffer)(env, response.len(), &mut data, &mut result) != OK {
                return usage();
            }
            std::ptr::copy_nonoverlapping(response.as_ptr(), data as *mut u8, response.len());
        }
        return result;
    }
    let mut copy_data: *mut c_void = null_mut();
    if (api.create_buffer_copy)(
        env,
        response.len(),
        response.as_ptr() as *const c_void,
        &mut copy_data,
        &mut result,
    ) != OK
    {
        return usage();
    }
    result
}

/// The registration entry point Node looks up in a loaded addon.
///
/// # Safety
/// Called by Node with a valid environment and exports object.
#[no_mangle]
pub unsafe extern "C" fn napi_register_module_v1(env: Env, exports: Value) -> Value {
    let Some(api) = api() else {
        throw(
            env,
            c"oa: this Node does not provide the Node-API functions the native module needs",
        );
        return null_mut();
    };
    let mut function: Value = null_mut();
    let created = (api.create_function)(
        env,
        c"call".as_ptr(),
        AUTO_LENGTH,
        node_call,
        null_mut(),
        &mut function,
    ) == OK;
    if created && (api.set_named_property)(env, exports, c"call".as_ptr(), function) == OK {
        return exports;
    }
    throw(env, c"oa: could not register the call function");
    null_mut()
}

/// Throws a JavaScript `Error`, resolving only the one function needed to do so, so that a host missing the rest of Node-API still makes `require` fail with a reason; the facade then falls back to the wasm module.
unsafe fn throw(env: Env, message: &CStr) {
    let throw_error: Option<unsafe extern "C" fn(Env, *const c_char, *const c_char) -> c_int> =
        resolve::function(c"napi_throw_error");
    if let Some(throw_error) = throw_error {
        throw_error(env, std::ptr::null(), message.as_ptr());
    }
}
