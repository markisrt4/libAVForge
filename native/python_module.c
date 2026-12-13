#define PY_SSIZE_T_CLEAN
#include <Python.h>

/* ctypes binds the public C ABI from this packaged shared object. */
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT,
                                    "_capture",
                                    "Native AVForge capture ABI.",
                                    -1,
                                    NULL,
                                    NULL,
                                    NULL,
                                    NULL,
                                    NULL};

PyMODINIT_FUNC PyInit__capture(void) { return PyModule_Create(&module); }
