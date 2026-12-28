/* HK3DS-Setup.exe: the Windows starter for tools/hk3ds_setup.py.
 *
 * It sets up, once, in %LOCALAPPDATA%\HK3DS:
 *   python\   a private Python (the official build, from nuget.org) with numpy, Pillow, PyYAML and cryptography
 *   src\      the HK3DS tools from the newest GitHub release (checked every run, so this .exe never goes stale)
 * then runs src\tools\hk3ds_setup.py, which does the real work. Nothing is installed system-wide, and deleting the
 * HK3DS folder removes all of it. Arguments are passed on to the setup (HK3DS-Setup.exe --help lists them).
 *
 * Built by .github/workflows/release.yml:
 *   x86_64-w64-mingw32-windres launcher.rc -O coff -o launcher.res
 *   x86_64-w64-mingw32-gcc -O2 -municode -static -o HK3DS-Setup.exe launcher.c launcher.res -lurlmon
 */
#define WIN32_LEAN_AND_MEAN
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <urlmon.h>
#include <stdio.h>
#include <wchar.h>

#define PY_VERSION L"3.13.17"
#define REPO L"silviognotti/HK3DS"
#define SRC_ZIP L"hk3ds-setup-src.zip"

static wchar_t home[MAX_PATH], sys32[MAX_PATH];

/* printf to the console, in Unicode (a user folder can have any letters in it) */
static void say(const wchar_t *fmt, ...) {
    wchar_t buf[2048]; va_list a; va_start(a, fmt); int n = _vsnwprintf(buf, 2047, fmt, a); va_end(a);
    if (n < 0) n = 2047;
    buf[n] = 0;
    DWORD w; HANDLE h = GetStdHandle(STD_OUTPUT_HANDLE);
    if (!WriteConsoleW(h, buf, (DWORD)n, &w, NULL)) { fputws(buf, stdout); fflush(stdout); }
}

static int exists(const wchar_t *p) { return GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES; }

/* runs a command line and waits; returns its exit code (or -1 if it couldn't start) */
static int run(const wchar_t *cmdline, const wchar_t *cwd) {
    STARTUPINFOW si = {sizeof si}; PROCESS_INFORMATION pi;
    wchar_t *c = _wcsdup(cmdline);
    if (!CreateProcessW(NULL, c, NULL, NULL, FALSE, 0, NULL, cwd, &si, &pi)) { free(c); return -1; }
    free(c);
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 1; GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess); CloseHandle(pi.hThread);
    return (int)code;
}

/* url -> file: Windows' own curl.exe (Windows 10 1803 and later), else the system downloader */
static int download(const wchar_t *url, const wchar_t *file) {
    wchar_t curl[MAX_PATH], cmd[4096];
    DeleteFileW(file);
    swprintf(curl, MAX_PATH, L"%ls\\curl.exe", sys32);
    if (exists(curl)) {
        swprintf(cmd, 4096, L"\"%ls\" -L --fail --retry 3 --progress-bar -o \"%ls\" \"%ls\"", curl, file, url);
        if (run(cmd, NULL) == 0 && exists(file)) return 1;
    }
    return URLDownloadToFileW(NULL, url, file, 0, NULL) == S_OK && exists(file);
}

static void rmtree(const wchar_t *dir) {
    if (!exists(dir)) return;
    wchar_t from[MAX_PATH + 2] = {0};
    wcsncpy(from, dir, MAX_PATH);          /* double-NUL terminated, as SHFileOperation wants */
    SHFILEOPSTRUCTW op = {0};
    op.wFunc = FO_DELETE; op.pFrom = from; op.fFlags = FOF_NO_UI;
    SHFileOperationW(&op);
}

/* zip -> folder: Windows' own tar.exe, else PowerShell's Expand-Archive */
static int unzip(const wchar_t *zip, const wchar_t *dir) {
    wchar_t tar[MAX_PATH], cmd[4096];
    rmtree(dir); CreateDirectoryW(dir, NULL);
    swprintf(tar, MAX_PATH, L"%ls\\tar.exe", sys32);
    if (exists(tar)) {
        swprintf(cmd, 4096, L"\"%ls\" -xf \"%ls\" -C \"%ls\"", tar, zip, dir);
        if (run(cmd, NULL) == 0) return 1;
    }
    // (a -Command line runs under any execution policy: no "-ExecutionPolicy Bypass", which antivirus heuristics count
    // against a program, issue #69)
    swprintf(cmd, 4096, L"powershell.exe -NoProfile -Command \"Expand-Archive -Force -LiteralPath '%ls' "
             L"-DestinationPath '%ls'\"", zip, dir);
    return run(cmd, NULL) == 0;
}

static int finish(int code) {
    say(L"\nPress Enter to close this window.");
    getwchar();
    return code;
}

int wmain(int argc, wchar_t **argv) {
    wchar_t p[MAX_PATH], q[MAX_PATH], cmd[8192], py[MAX_PATH];
    SetConsoleOutputCP(CP_UTF8);
    SetConsoleTitleW(L"HK3DS Setup");
    /* no QuickEdit: a click in the old console window would otherwise pause the hours-long build until a key is pressed */
    HANDLE in = GetStdHandle(STD_INPUT_HANDLE); DWORD mode;
    if (GetConsoleMode(in, &mode)) SetConsoleMode(in, (mode & ~0x0040u) | 0x0080u);   /* ~QUICK_EDIT, EXTENDED_FLAGS */
    GetSystemDirectoryW(sys32, MAX_PATH);
    if (!GetEnvironmentVariableW(L"LOCALAPPDATA", p, MAX_PATH)) { say(L"No LOCALAPPDATA folder.\n"); return finish(1); }
    swprintf(home, MAX_PATH, L"%ls\\HK3DS", p);
    CreateDirectoryW(home, NULL);
    SetEnvironmentVariableW(L"HK3DS_HOME", home);
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    say(L"HK3DS Setup\n(its own files: %ls)\n\n", home);

    /* 1. Python */
    swprintf(py, MAX_PATH, L"%ls\\python\\python.exe", home);
    if (!exists(py)) {
        say(L"Getting Python " PY_VERSION L" (about 15 MB, once)...\n");
        swprintf(p, MAX_PATH, L"%ls\\python.zip", home);
        if (!download(L"https://www.nuget.org/api/v2/package/python/" PY_VERSION, p)) {
            say(L"Couldn't download Python. Check the internet connection and run this again.\n"); return finish(1);
        }
        swprintf(q, MAX_PATH, L"%ls\\python.tmp", home);
        if (!unzip(p, q)) { say(L"Couldn't unpack Python (%ls).\n", p); return finish(1); }
        DeleteFileW(p);
        swprintf(p, MAX_PATH, L"%ls\\tools", q);
        swprintf(cmd, MAX_PATH, L"%ls\\python", home);
        rmtree(cmd);
        if (!MoveFileW(p, cmd)) { say(L"Couldn't set up Python in %ls.\n", cmd); return finish(1); }
        rmtree(q);
    }
    swprintf(cmd, 8192, L"\"%ls\" -c \"import numpy, PIL, yaml, cryptography\"", py);
    if (run(cmd, NULL) != 0) {
        say(L"Getting the Python packages the build uses (numpy, Pillow, PyYAML, cryptography; once)...\n");
        swprintf(cmd, 8192, L"\"%ls\" -m pip install --disable-pip-version-check --no-warn-script-location "
                 L"numpy Pillow PyYAML cryptography", py);
        if (run(cmd, NULL) != 0) { say(L"\nCouldn't install the Python packages (see above).\n"); return finish(1); }
    }

    /* 2. the HK3DS tools, from the newest release */
    say(L"Getting the newest HK3DS tools...\n");
    swprintf(p, MAX_PATH, L"%ls\\" SRC_ZIP, home);
    swprintf(q, MAX_PATH, L"%ls\\src.new", home);
    wchar_t src[MAX_PATH]; swprintf(src, MAX_PATH, L"%ls\\src", home);
    wchar_t url[1024] = L"https://github.com/" REPO L"/releases/latest/download/" SRC_ZIP;
    GetEnvironmentVariableW(L"HK3DS_SRC_URL", url, 1024);      /* (for testing a branch: its archive's URL) */
    if (download(url, p) && unzip(p, q)) {
        wchar_t chk[MAX_PATH], top[MAX_PATH]; swprintf(chk, MAX_PATH, L"%ls\\tools\\hk3ds_setup.py", q);
        wcscpy(top, q);
        if (!exists(chk)) {          /* GitHub's own archives put everything in one folder */
            WIN32_FIND_DATAW fd; wchar_t pat[MAX_PATH]; swprintf(pat, MAX_PATH, L"%ls\\*", q);
            HANDLE h = FindFirstFileW(pat, &fd);
            if (h != INVALID_HANDLE_VALUE) {
                do {
                    if ((fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && fd.cFileName[0] != L'.') {
                        swprintf(top, MAX_PATH, L"%ls\\%ls", q, fd.cFileName);
                        swprintf(chk, MAX_PATH, L"%ls\\tools\\hk3ds_setup.py", top);
                        if (exists(chk)) break;
                    }
                } while (FindNextFileW(h, &fd));
                FindClose(h);
            }
        }
        if (exists(chk)) { rmtree(src); MoveFileW(top, src); }
        rmtree(q);
        DeleteFileW(p);
    } else if (exists(src)) {
        say(L"(couldn't reach GitHub: using the tools from last time)\n");
    } else {
        say(L"Couldn't download the HK3DS tools from github.com/" REPO L"/releases. Check the internet connection.\n");
        return finish(1);
    }

    /* 3. the setup itself */
    int n = swprintf(cmd, 8192, L"\"%ls\" -X utf8 \"%ls\\tools\\hk3ds_setup.py\"", py, src);
    for (int i = 1; i < argc && n > 0 && n < 7000; i++) n += swprintf(cmd + n, 8192 - n, L" \"%ls\"", argv[i]);
    say(L"\n");
    return finish(run(cmd, src));
}
