# On Windows, tools/build.py puts this folder on PYTHONPATH, so Python loads it at startup in every build tool.
# It makes the tools behave as they do on Linux, where they were written:
#  - text files are written with '\n' line ends, not '\r\n' (the 3DS game reads them byte for byte);
#  - paths use '/': os.walk, glob, os.path.join and friends give 'C:/HK3DS/hkdata/ex/...', so the tools' own
#    'folder/name' strings, splits and comparisons work unchanged. (Windows itself accepts '/' everywhere.)
# Text is UTF-8 because build.py sets PYTHONUTF8=1. Nothing here runs on other systems.
import os, sys

if os.name == 'nt':
    import builtins, io, glob, ntpath, types

    _open = io.open

    def _text_open(file, mode='r', buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
        if newline is None and 'b' not in mode and any(c in mode for c in 'wax+'):
            newline = '\n'
        return _open(file, mode, buffering, encoding, errors, newline, closefd, opener)

    builtins.open = io.open = _text_open

    def _slashes(fn):
        def f(*a, **k):
            r = fn(*a, **k)
            return r.replace('\\', '/') if isinstance(r, str) else r
        f.__name__ = fn.__name__; f.__doc__ = fn.__doc__
        return f

    # os.path becomes a copy of ntpath whose path-making functions give '/'. ntpath itself stays as it is: its own
    # functions call each other (relpath splits abspath's result on '\'), so they must keep getting '\'.
    _p = types.ModuleType('ntpath_slashes', ntpath.__doc__)
    _p.__dict__.update({k: v for k, v in vars(ntpath).items() if not (k.startswith('__') and k.endswith('__'))})
    for _n in ('join', 'abspath', 'normpath', 'realpath', 'relpath', 'expanduser', 'expandvars'):
        setattr(_p, _n, _slashes(getattr(ntpath, _n)))
    os.path = _p
    sys.modules['os.path'] = _p
    os.getcwd = _slashes(os.getcwd)

    _iglob = glob.iglob

    def _iglob2(*a, **k): return (p.replace('\\', '/') if isinstance(p, str) else p for p in _iglob(*a, **k))
    def _glob2(*a, **k): return list(_iglob2(*a, **k))
    glob.glob, glob.iglob = _glob2, _iglob2

    _walk = os.walk

    def _walk2(top, *a, **k):
        for root, dirs, files in _walk(top, *a, **k):
            yield (root.replace('\\', '/') if isinstance(root, str) else root), dirs, files
    os.walk = _walk2
