"""Runs a PAC file through Apple's own engine, the one the phone's software shares."""

import ctypes
import ctypes.util
import sys

if sys.platform == "darwin":
    _cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
    _net = ctypes.CDLL(ctypes.util.find_library("CFNetwork"))
    _p, _n = ctypes.c_void_p, ctypes.c_long
    for lib, name, result, args in [
        (_cf, "CFStringCreateWithCString", _p, [_p, ctypes.c_char_p, ctypes.c_uint32]),
        (_cf, "CFURLCreateWithString", _p, [_p, _p, _p]),
        (_cf, "CFArrayGetCount", _n, [_p]),
        (_cf, "CFArrayGetValueAtIndex", _p, [_p, _n]),
        (_cf, "CFDictionaryGetValue", _p, [_p, _p]),
        (_cf, "CFStringGetCString", ctypes.c_bool, [_p, ctypes.c_char_p, _n, ctypes.c_uint32]),
        (_net, "CFNetworkCopyProxiesForAutoConfigurationScript", _p, [_p, _p, _p]),
    ]:
        f = getattr(lib, name)
        f.restype, f.argtypes = result, args
_UTF8 = 0x08000100


def _string(text):
    return _cf.CFStringCreateWithCString(None, text.encode(), _UTF8)


def route(pac: str, url: str) -> list[str]:
    error = _p()
    found = _net.CFNetworkCopyProxiesForAutoConfigurationScript(
        _string(pac), _cf.CFURLCreateWithString(None, _string(url), None), ctypes.byref(error)
    )
    assert found, "Apple's engine rejected the file"
    host_key = _p.in_dll(_net, "kCFProxyHostNameKey")
    out = []
    for i in range(_cf.CFArrayGetCount(found)):
        host = _cf.CFDictionaryGetValue(_cf.CFArrayGetValueAtIndex(found, i), host_key)
        if not host:
            out.append("DIRECT")
            continue
        buffer = ctypes.create_string_buffer(256)
        _cf.CFStringGetCString(host, buffer, 256, _UTF8)
        out.append(buffer.value.decode())
    return out
