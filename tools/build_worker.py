#!/usr/bin/env python3
"""One of tools/build.py's workers: a Python that stays running and runs build tools one after the other, so the
build doesn't start a new Python (and import numpy, Pillow, PyYAML...) for every tool and every room. On Windows that
start-up, with the antivirus checking each one, was most of a build's time.

Each run is as if the tool had its own process: its arguments in sys.argv, its output (and its programs', ffmpeg's)
into its log, no input, the environment, working folder and sys.path put back after it, and this folder's own modules
(hkcommon, build_room...) imported afresh, so nothing a tool leaves in them reaches the next one. Only the third-party
modules stay loaded.

build.py writes one task per line on this program's input, as JSON: {"script": path, "args": [...], "log": path,
"env": {name: value or null}}, and reads one line back for each: {"rc": exit code}.
"""
import os, sys, json, runpy, traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def set_std(fd, which):
    """Windows: the process's standard handle (which: -10 input, -11 output, -12 error) to fd's. The programs a tool
    starts (ffmpeg) get the standard handles, not file descriptors 0-2, so they must follow every redirection, or
    ffmpeg would write into (and read keys from) the pipes to build.py."""
    if os.name == 'nt':
        import ctypes, msvcrt
        ctypes.windll.kernel32.SetStdHandle(which, msvcrt.get_osfhandle(fd))


def main():
    tasks = os.fdopen(os.dup(0), 'r', encoding='utf-8')            # the tasks come in on a copy of the input...
    replies = os.fdopen(os.dup(1), 'w', encoding='utf-8')          # ...and the replies go out on a copy of the output
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0); os.close(null)                               # so the tools (and ffmpeg) read nothing from them
    set_std(0, -10)
    sys.stdin = open(os.devnull, encoding='utf-8')
    base_path, base_env, base_cwd = list(sys.path), dict(os.environ), os.getcwd()
    base_mods = set(sys.modules)
    for line in tasks:
        t = json.loads(line)
        for k, v in (t.get('env') or {}).items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        sys.stdout.flush(); sys.stderr.flush()
        fd = os.open(t['log'], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        out1, out2 = os.dup(1), os.dup(2)
        os.dup2(fd, 1); os.dup2(fd, 2); os.close(fd)
        set_std(1, -11); set_std(2, -12)
        rc = 0
        try:
            sys.argv = [t['script']] + t['args']
            sys.path[:] = [os.path.dirname(t['script'])] + base_path[1:]
            runpy.run_path(t['script'], run_name='__main__')
        except SystemExit as e:
            if e.code is None: rc = 0
            elif isinstance(e.code, int): rc = e.code
            else: print(e.code, file=sys.stderr); rc = 1
        except BaseException:
            traceback.print_exc(); rc = 1
        finally:
            try: sys.stdout.flush(); sys.stderr.flush()
            except Exception: pass
            os.dup2(out1, 1); os.dup2(out2, 2); os.close(out1); os.close(out2)
            set_std(1, -11); set_std(2, -12)
            os.chdir(base_cwd)
            sys.path[:] = base_path
            os.environ.clear(); os.environ.update(base_env)
            for m in [m for m, mod in sys.modules.items() if m not in base_mods and
                      os.path.dirname(os.path.abspath(getattr(mod, '__file__', None) or '/')) == HERE]:
                del sys.modules[m]
        replies.write(json.dumps({'rc': rc}) + '\n'); replies.flush()


if __name__ == '__main__':
    main()
