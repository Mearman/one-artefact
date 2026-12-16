//! One shared library that is both a Python extension module and a Node addon.
//!
//! The library exports the entry point each host looks for (`PyInit__oa_native` and `napi_register_module_v1`) and resolves every host function at run time (`resolve`). It therefore has no link-time dependency on either host, and importing it into the other host's process is never attempted.

mod node;
mod python;
mod resolve;
