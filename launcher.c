/*
 * launcher.c
 * 轻量原生启动器：不内嵌源码与依赖，只调用同目录下的 launcher.py。
 *
 * 编译（MinGW-w64，GUI 子系统，双击不弹出控制台窗口）：
 *   gcc -Os -s -municode -mwindows -o 文档评估系统.exe launcher.c -luser32
 *
 * 查找 Python 的顺序（优先 pythonw.exe，且子进程使用 CREATE_NO_WINDOW）：
 *   1. 环境变量 DOC_EVAL_PYTHON 指定的解释器
 *   2. <exe 目录>\.venv\Scripts\pythonw.exe / python.exe
 *   3. <exe 目录>\python\pythonw.exe / python.exe
 *   4. PATH 中的 pythonw.exe / python.exe / pyw.exe / py.exe
 */

#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <wchar.h>
#include <stdio.h>

#define PATH_CAP 32768

static void show_error(const wchar_t *msg) {
    MessageBoxW(NULL, msg, L"大模型生成文档评估系统", MB_OK | MB_ICONERROR);
}

static int file_exists(const wchar_t *path) {
    DWORD attr = GetFileAttributesW(path);
    return attr != INVALID_FILE_ATTRIBUTES && !(attr & FILE_ATTRIBUTE_DIRECTORY);
}

static int exe_dir(wchar_t *out, DWORD cap) {
    DWORD n = GetModuleFileNameW(NULL, out, cap);
    if (n == 0 || n >= cap) return 0;
    wchar_t *slash = wcsrchr(out, L'\\');
    if (!slash) return 0;
    *slash = L'\0';
    return 1;
}

static int find_python(wchar_t *out, DWORD cap) {
    const wchar_t *env = _wgetenv(L"DOC_EVAL_PYTHON");
    if (env && env[0]) {
        wcsncpy(out, env, cap - 1);
        out[cap - 1] = L'\0';
        return 1;
    }

    const wchar_t *rel[] = {
        L"\\.venv\\Scripts\\pythonw.exe",
        L"\\.venv\\Scripts\\python.exe",
        L"\\python\\pythonw.exe",
        L"\\python\\python.exe",
    };
    wchar_t dir[PATH_CAP];
    if (exe_dir(dir, PATH_CAP)) {
        for (int i = 0; i < (int)(sizeof(rel) / sizeof(rel[0])); i++) {
            if (wcslen(dir) + wcslen(rel[i]) + 1 < cap) {
                wcscpy(out, dir);
                wcscat(out, rel[i]);
                if (file_exists(out)) return 1;
            }
        }
    }

    const wchar_t *from_path[] = {L"pythonw.exe", L"python.exe", L"pyw.exe", L"py.exe"};
    for (int i = 0; i < (int)(sizeof(from_path) / sizeof(from_path[0])); i++) {
        DWORD n = SearchPathW(NULL, from_path[i], NULL, cap, out, NULL);
        if (n > 0 && n < cap) return 1;
    }
    return 0;
}

int WINAPI wWinMain(HINSTANCE hInstance, HINSTANCE hPrevInstance, PWSTR lpCmdLine, int nCmdShow) {
    (void)hInstance;
    (void)hPrevInstance;
    (void)lpCmdLine;
    (void)nCmdShow;
    wchar_t dir[PATH_CAP];
    if (!exe_dir(dir, PATH_CAP)) {
        show_error(L"无法确定程序所在目录。");
        return 1;
    }

    wchar_t script[PATH_CAP];
    if (wcslen(dir) + wcslen(L"\\launcher.py") + 1 >= PATH_CAP) {
        show_error(L"程序路径过长。");
        return 1;
    }
    wcscpy(script, dir);
    wcscat(script, L"\\launcher.py");
    if (!file_exists(script)) {
        show_error(L"未找到 launcher.py，请将本程序放在项目文件夹内再运行。");
        return 1;
    }

    wchar_t python[PATH_CAP];
    if (!find_python(python, PATH_CAP) || !file_exists(python)) {
        show_error(L"未找到可用的 Python 解释器。请安装 Python 3 并执行 pip install -r requirements.txt，或创建 .venv 虚拟环境后重试。");
        return 1;
    }

    wchar_t cmd[PATH_CAP * 2];
    const wchar_t *base = wcsrchr(python, L'\\');
    int is_py_launcher = base && (_wcsicmp(base + 1, L"py.exe") == 0 || _wcsicmp(base + 1, L"pyw.exe") == 0);
    int len = is_py_launcher
        ? _snwprintf(cmd, PATH_CAP * 2, L"\"%ls\" -3 \"%ls\"", python, script)
        : _snwprintf(cmd, PATH_CAP * 2, L"\"%ls\" \"%ls\"", python, script);
    if (len <= 0 || len >= PATH_CAP * 2) {
        show_error(L"启动命令过长。");
        return 1;
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    ZeroMemory(&pi, sizeof(pi));
    si.cb = sizeof(si);

    if (!CreateProcessW(python, cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, dir, &si, &pi)) {
        wchar_t msg[512];
        _snwprintf(msg, 512, L"启动失败（错误码 %lu），请确认 Python 环境可用。", GetLastError());
        show_error(msg);
        return 1;
    }

    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return (int)code;
}
