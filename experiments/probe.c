/* A minimal module that is both a Python extension and a Node addon, used by link_time.py.
 *
 * Built with -DDIRECT the host functions are referenced as ordinary undefined symbols, the way a conventional extension is written. With -DDIRECT -DWEAK the same references are weak, so an undefined one resolves to null instead of failing the load. Built without either, every host function is looked up by name at run time in the process that imported the file. The module exposes one function, ping, which returns 1 in either host.
 */
#include <stddef.h>

typedef void *napi_env;
typedef void *napi_value;
typedef void *napi_callback_info;
typedef napi_value (*napi_callback)(napi_env, napi_callback_info);

typedef struct { long refcount; void *type; void *init; long index; void *copy; } module_def_base;
typedef struct { const char *name; void *(*function)(void *, void *); int flags; const char *doc; } method_def;
typedef struct {
  module_def_base base;
  const char *name, *doc;
  long size;
  method_def *methods;
  void *slots, *traverse, *clear, *free;
} module_def;

#ifdef DIRECT
#ifdef WEAK
#define HOST __attribute__((weak))
#else
#define HOST
#endif
extern HOST void *PyModule_Create2(module_def *, int);
extern HOST void *PyLong_FromLong(long);
extern HOST int napi_create_function(napi_env, const char *, size_t, napi_callback, void *, napi_value *);
extern HOST int napi_set_named_property(napi_env, napi_value, const char *, napi_value);
extern HOST int napi_create_int32(napi_env, int, napi_value *);
#define CREATE_MODULE PyModule_Create2
#define LONG_FROM PyLong_FromLong
#define FUNCTION_CREATE napi_create_function
#define PROPERTY_SET napi_set_named_property
#define INT_CREATE napi_create_int32
#else
#include <dlfcn.h>
#ifndef RTLD_DEFAULT
#define RTLD_DEFAULT ((void *)0)
#endif
#define LOOKUP(type, name) ((type)dlsym(RTLD_DEFAULT, name))
#define CREATE_MODULE LOOKUP(void *(*)(module_def *, int), "PyModule_Create2")
#define LONG_FROM LOOKUP(void *(*)(long), "PyLong_FromLong")
#define FUNCTION_CREATE LOOKUP(int (*)(napi_env, const char *, size_t, napi_callback, void *, napi_value *), "napi_create_function")
#define PROPERTY_SET LOOKUP(int (*)(napi_env, napi_value, const char *, napi_value), "napi_set_named_property")
#define INT_CREATE LOOKUP(int (*)(napi_env, int, napi_value *), "napi_create_int32")
#endif

static void *py_ping(void *self, void *args) {
  (void)self;
  (void)args;
  return LONG_FROM(1);
}

static method_def methods[] = {{"ping", py_ping, 3, 0}, {0, 0, 0, 0}};
static module_def definition = {{1, 0, 0, 0, 0}, "probe", 0, -1, methods, 0, 0, 0, 0};

void *PyInit_probe(void) { return CREATE_MODULE(&definition, 3); }

static napi_value node_ping(napi_env env, napi_callback_info info) {
  napi_value result = NULL;
  (void)info;
  INT_CREATE(env, 1, &result);
  return result;
}

napi_value napi_register_module_v1(napi_env env, napi_value exports) {
  napi_value function = NULL;
  FUNCTION_CREATE(env, "ping", (size_t)-1, node_ping, NULL, &function);
  PROPERTY_SET(env, exports, "ping", function);
  return exports;
}
