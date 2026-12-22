/*
 * launcher.c
 * 便携版原生启动器：只调用同目录 python\pythonw.exe 运行 main.py。
 * 运行时与依赖随软件分发，不探测系统 Python、不联网、不创建虚拟环境。
 *
 * 编译（MinGW-w64，GUI 子系统，双击不弹控制台）：
 *   gcc -Os -s -municode -mwindows -Wall -Wextra -o "文档评估系统.exe" launcher.c -luser32
 *
 * 子进程非 0 退出时，读取 main.py 写入的错误文件弹窗，避免「点了没有反应」。
 * 错误文件按 exe 目录哈希命名（DOC_EVAL_STATE_ID），多个软件副本互不影响。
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
#include <string.h>

#define PATH_CAP 32768
#define ERROR_STEM L"launcher_error"

static wchar_t g_state_id[16] = L"";

static void show_error(const wchar_t *msg) {
    MessageBoxW(NULL, msg, L"文档评估系统 · 启动失败", MB_OK | MB_ICONERROR);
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

static int join_path(const wchar_t *dir, const wchar_t *suffix, wchar_t *out, DWORD cap) {
    int n = _snwprintf(out, cap, L"%ls%ls", dir, suffix);
    return n > 0 && (DWORD)n < cap;
}

/* 诊断文件目录：%LOCALAPPDATA%\DocEvaluator（可用 DOC_EVAL_CONFIG_DIR 覆盖） */
static int state_path(wchar_t *out, DWORD cap, const wchar_t *filename) {
    wchar_t dir[PATH_CAP];
    DWORD n = GetEnvironmentVariableW(L"DOC_EVAL_CONFIG_DIR", dir, PATH_CAP);
    if (!(n > 0 && n < PATH_CAP)) {
        n = GetEnvironmentVariableW(L"LOCALAPPDATA", dir, PATH_CAP);
        if (!(n > 0 && n < PATH_CAP)) {
            n = GetEnvironmentVariableW(L"APPDATA", dir, PATH_CAP);
        }
        if (!(n > 0 && n < PATH_CAP)) return 0;
        if (wcslen(dir) + wcslen(L"\\DocEvaluator") + 1 >= PATH_CAP) return 0;
        wcscat(dir, L"\\DocEvaluator");
    }
    if (wcslen(dir) + wcslen(filename) + 2 >= PATH_CAP) return 0;
    int written = _snwprintf(out, cap, L"%ls\\%ls", dir, filename);
    return written > 0 && (DWORD)written < cap;
}

/* 当前副本标识：exe 目录路径的 FNV-1a 哈希（小写 ASCII），8 位十六进制 */
static void init_state_id(const wchar_t *dir) {
    DWORD h = 2166136261u;
    for (const wchar_t *p = dir; *p; ++p) {
        wchar_t c = *p;
        if (c >= L'A' && c <= L'Z') c = (wchar_t)(c + 32);
        h ^= (DWORD)(c & 0xFFu);
        h *= 16777619u;
        h ^= (DWORD)((c >> 8) & 0xFFu);
        h *= 16777619u;
    }
    _snwprintf(g_state_id, 16, L"%08x", (unsigned int)h);
    g_state_id[15] = L'\0';
}

static int error_file_path(wchar_t *out, DWORD cap) {
    wchar_t filename[128];
    _snwprintf(filename, 128, L"%ls-%ls.txt", ERROR_STEM, g_state_id);
    filename[127] = L'\0';
    return state_path(out, cap, filename);
}

static void show_child_error(DWORD code) {
    wchar_t err_path[PATH_CAP];
    static char buf[16384];
    size_t len = 0;
    if (error_file_path(err_path, PATH_CAP)) {
        FILE *fp = _wfopen(err_path, L"rb");
        if (fp) {
            len = fread(buf, 1, sizeof(buf) - 1, fp);
            fclose(fp);
        }
    }
    if (len > 0) {
        buf[len] = '\0';
        while (len > 0 && (buf[len - 1] == '\n' || buf[len - 1] == '\r' ||
                           buf[len - 1] == ' ' || buf[len - 1] == '\t')) {
            buf[--len] = '\0';
        }
        if (len > 0) {
            static wchar_t wmsg[16384];
            if (MultiByteToWideChar(CP_UTF8, 0, buf, -1, wmsg, 16384) > 0) {
                MessageBoxW(NULL, wmsg, L"文档评估系统 · 启动失败", MB_OK | MB_ICONERROR);
                return;
            }
        }
    }
    wchar_t msg[PATH_CAP + 256];
    if (!error_file_path(err_path, PATH_CAP)) {
        wcscpy(err_path, L"%LOCALAPPDATA%\\DocEvaluator\\launcher_error-*.txt");
    }
    _snwprintf(msg, PATH_CAP + 256,
               L"程序启动失败（退出码 %lu）。\n错误详情文件：%ls", code, err_path);
    MessageBoxW(NULL, msg, L"文档评估系统 · 启动失败", MB_OK | MB_ICONERROR);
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
    init_state_id(dir);

    wchar_t python[PATH_CAP], script[PATH_CAP];
    if (!join_path(dir, L"\\python\\pythonw.exe", python, PATH_CAP) ||
        !join_path(dir, L"\\main.py", script, PATH_CAP)) {
        show_error(L"程序路径过长。");
        return 1;
    }
    if (!file_exists(python) || !file_exists(script)) {
        show_error(
            L"软件文件不完整：缺少 python\\pythonw.exe 或 main.py。\n"
            L"请重新解压完整软件包后再运行。");
        return 1;
    }

    wchar_t err_path[PATH_CAP];
    if (error_file_path(err_path, PATH_CAP)) DeleteFileW(err_path);

    wchar_t cmd[PATH_CAP * 2];
    int len = _snwprintf(cmd, PATH_CAP * 2, L"\"%ls\" \"%ls\"", python, script);
    if (len <= 0 || len >= PATH_CAP * 2) {
        show_error(L"启动命令过长。");
        return 1;
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    ZeroMemory(&pi, sizeof(pi));
    si.cb = sizeof(si);
    SetEnvironmentVariableW(L"DOC_EVAL_STATE_ID", g_state_id);

    if (!CreateProcessW(python, cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, dir, &si, &pi)) {
        wchar_t msg[512];
        _snwprintf(msg, 512, L"启动失败（错误码 %lu），请确认软件目录完整且未被安全软件拦截。",
                   GetLastError());
        show_error(msg);
        return 1;
    }

    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    if (code != 0) show_child_error(code);
    return (int)code;
}
