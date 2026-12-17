//! The Python adapter: exposes `call(op, payload)` through CPython's stable ABI.
//!
//! The structures below mirror the stable ABI layout of `PyModuleDef` and `PyMethodDef`, which does not change across CPython 3 releases built with the GIL.

use crate::resolve;
use std::ffi::{c_char, c_int, c_void, CStr};
use std::ptr::{addr_of_mut, null, null_mut};
use std::sync::OnceLock;

#[repr(C)]
struct ModuleDefBase {
    refcount: isize,
    object_type: *const c_void,
    init: *const c_void,
    index: isize,
    copy: *const c_void,
}

#[repr(C)]
struct ModuleDef {
    base: ModuleDefBase,
    name: *const c_char,
    doc: *const c_char,
    size: isize,
    methods: *mut MethodDef,
    slots: *mut c_void,
    traverse: *const c_void,
    clear: *const c_void,
    free: *const c_void,
}

#[repr(C)]
struct MethodDef {
    name: *const c_char,
    function: Option<unsafe extern "C" fn(*mut Object, *mut Object) -> *mut Object>,
    flags: c_int,
    doc: *const c_char,
}

type Object = c_void;
type ParseTuple = unsafe extern "C" fn(*mut Object, *const c_char, ...) -> c_int;
type BytesAsString = unsafe extern "C" fn(*mut Object, *mut *mut c_char, *mut isize) -> c_int;
type BytesFromString = unsafe extern "C" fn(*const c_char, isize) -> *mut Object;
type ModuleCreate = unsafe extern "C" fn(*mut ModuleDef, c_int) -> *mut Object;
type ErrSetString = unsafe extern "C" fn(*mut Object, *const c_char);
type NumberIndex = unsafe extern "C" fn(*mut Object) -> *mut Object;
type LongAsLongLongAndOverflow = unsafe extern "C" fn(*mut Object, *mut c_int) -> i64;
type DecRef = unsafe extern "C" fn(*mut Object);
type IsInstance = unsafe extern "C" fn(*mut Object, *mut Object) -> c_int;

struct Api {
    parse_tuple: ParseTuple,
    bytes_as_string: BytesAsString,
    bytes_from_string: BytesFromString,
    module_create: ModuleCreate,
    err_set_string: ErrSetString,
    import_error: *mut Object,
    overflow_error: *mut Object,
    number_index: NumberIndex,
    long_as_long_long_and_overflow: LongAsLongLongAndOverflow,
    dec_ref: DecRef,
    is_instance: IsInstance,
    bool_type: *mut Object,
    type_error: *mut Object,
}

// The only raw pointer is the address of CPython's exception type object, which lives for the whole process.
unsafe impl Send for Api {}
unsafe impl Sync for Api {}

fn api() -> Option<&'static Api> {
    static API: OnceLock<Option<Api>> = OnceLock::new();
    API.get_or_init(|| unsafe {
        Some(Api {
            parse_tuple: resolve::function(c"PyArg_ParseTuple")?,
            bytes_as_string: resolve::function(c"PyBytes_AsStringAndSize")?,
            bytes_from_string: resolve::function(c"PyBytes_FromStringAndSize")?,
            module_create: resolve::function(c"PyModule_Create2")?,
            err_set_string: resolve::function(c"PyErr_SetString")?,
            import_error: *(resolve::data(c"PyExc_ImportError")? as *mut *mut Object),
            overflow_error: *(resolve::data(c"PyExc_OverflowError")? as *mut *mut Object),
            number_index: resolve::function(c"PyNumber_Index")?,
            long_as_long_long_and_overflow: resolve::function(c"PyLong_AsLongLongAndOverflow")?,
            dec_ref: resolve::function(c"Py_DecRef")?,
            is_instance: resolve::function(c"PyObject_IsInstance")?,
            bool_type: resolve::data(c"PyBool_Type")? as *mut Object,
            type_error: *(resolve::data(c"PyExc_TypeError")? as *mut *mut Object),
        })
    })
    .as_ref()
}

// METH_VARARGS
const METHOD_VARARGS: c_int = 1;
// The module API version of the stable ABI.
const MODULE_API_VERSION: c_int = 3;

static mut METHODS: [MethodDef; 2] = [
    MethodDef {
        name: c"call".as_ptr(),
        function: Some(py_call),
        flags: METHOD_VARARGS,
        doc: c"call(op, payload): handles one request frame and returns the response frame."
            .as_ptr(),
    },
    MethodDef {
        name: null(),
        function: None,
        flags: 0,
        doc: null(),
    },
];

static mut MODULE: ModuleDef = ModuleDef {
    base: ModuleDefBase {
        refcount: 1,
        object_type: null(),
        init: null(),
        index: 0,
        copy: null(),
    },
    name: c"_oa_native".as_ptr(),
    doc: null(),
    size: -1,
    methods: null_mut(),
    slots: null_mut(),
    traverse: null(),
    clear: null(),
    free: null(),
};

unsafe extern "C" fn py_call(_module: *mut Object, args: *mut Object) -> *mut Object {
    let Some(api) = api() else { return null_mut() };
    let mut op_object: *mut Object = null_mut();
    let mut payload: *mut Object = null_mut();
    if (api.parse_tuple)(
        args,
        c"OO".as_ptr(),
        &mut op_object as *mut *mut Object,
        &mut payload as *mut *mut Object,
    ) == 0
    {
        return null_mut();
    }
    // A bool is an integer to Python but not a number to Node, so it is refused here as it is there.
    match (api.is_instance)(op_object, api.bool_type) {
        0 => {}
        -1 => return null_mut(),
        _ => {
            (api.err_set_string)(
                api.type_error,
                c"operation identifier must be an integer, not a bool".as_ptr(),
            );
            return null_mut();
        }
    }
    // The operation identifier is an integer in 0..=0x7fffffff, the range the Node module and the facades accept, and anything else is refused here rather than read modulo 2^32: `PyNumber_Index` raises TypeError for a float or any other non-integer.
    let index = (api.number_index)(op_object);
    if index.is_null() {
        return null_mut();
    }
    let mut overflow: c_int = 0;
    let op = (api.long_as_long_long_and_overflow)(index, &mut overflow);
    (api.dec_ref)(index);
    if overflow != 0 || !(0..=0x7fff_ffff).contains(&op) {
        (api.err_set_string)(
            api.overflow_error,
            c"operation identifier out of range".as_ptr(),
        );
        return null_mut();
    }
    let mut data: *mut c_char = null_mut();
    let mut length: isize = 0;
    // Raises TypeError itself when the payload is not bytes.
    if (api.bytes_as_string)(payload, &mut data, &mut length) < 0 {
        return null_mut();
    }
    let input = if length == 0 {
        &[][..]
    } else {
        std::slice::from_raw_parts(data as *const u8, length as usize)
    };
    let response = oa_core::handle(op as u32, input);
    (api.bytes_from_string)(response.as_ptr() as *const c_char, response.len() as isize)
}

/// Raises `ImportError` with `message`, using only the two functions needed to do so, so that a host missing the rest of the API still reports why the import failed instead of CPython's generic error for a NULL return.
unsafe fn raise_import_error(message: &CStr) {
    let set: Option<ErrSetString> = resolve::function(c"PyErr_SetString");
    let class = resolve::data(c"PyExc_ImportError");
    if let (Some(set), Some(class)) = (set, class) {
        set(*(class as *mut *mut Object), message.as_ptr());
    }
}

/// The import entry point CPython looks for: `PyInit_` followed by the module's name.
///
/// # Safety
/// Called by CPython's import machinery with the interpreter initialised.
#[no_mangle]
pub unsafe extern "C" fn PyInit__oa_native() -> *mut Object {
    let Some(api) = api() else {
        raise_import_error(
            c"oa: this Python does not provide the stable ABI functions the native module needs",
        );
        return null_mut();
    };
    let module = addr_of_mut!(MODULE);
    (*module).methods = addr_of_mut!(METHODS) as *mut MethodDef;
    let created = (api.module_create)(module, MODULE_API_VERSION);
    if created.is_null() {
        (api.err_set_string)(
            api.import_error,
            c"oa: could not create the module".as_ptr(),
        );
    }
    created
}
