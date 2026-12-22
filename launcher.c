/*
 * launcher.c
 * 轻量原生启动器：不内嵌源码与依赖，只调用同目录下的 launcher.py。
 *
 * 编译（MinGW-w64，GUI 子系统，双击不弹出控制台窗口）：
 *   gcc -Os -s -municode -mwindows -o 文档评估系统.exe launcher.c -luser32
 *
 * 自动识别本机 Python 环境（优先 pythonw.exe，且子进程使用 CREATE_NO_WINDOW）：
 *   1. 环境变量 DOC_EVAL_PYTHON 指定的有效解释器
 *   2. <exe 目录>\.venv 或 .venv_auto\Scripts\pythonw.exe / python.exe
 *      （仅当 pyvenv.cfg 中 home 指向的本机基准 Python 确实存在时才使用）
 *   3. <exe 目录>\python\pythonw.exe / python.exe
 *   4. PATH 中的 pythonw.exe / python.exe / pyw.exe / py.exe（跳过应用商店占位程序）
 *   5. 本机常见安装目录（%LOCALAPPDATA%\Programs\Python、Program Files、C:\Python3*）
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

static int join_path(const wchar_t *dir, const wchar_t *suffix, wchar_t *out, DWORD cap) {
    int n = _snwprintf(out, cap, L"%ls%ls", dir, suffix);
    return n > 0 && (DWORD)n < cap;
}

static int contains_ci(const wchar_t *text, const wchar_t *needle) {
    size_t n = wcslen(needle);
    if (n == 0) return 1;
    for (const wchar_t *p = text; *p; ++p) {
        if (_wcsnicmp(p, needle, n) == 0) return 1;
    }
    return 0;
}

/*
 * 校验项目内虚拟环境是否能在本机使用：读取 <root>\<venv>\pyvenv.cfg，
 * 解析 home = ...，并确认该目录下存在 pythonw.exe 或 python.exe。
 * 复制到其他电脑/用户后 home 仍是原作者路径时返回 0，跳过该 .venv。
 */
static int venv_base_ok(const wchar_t *root, const wchar_t *venv_name) {
    wchar_t cfg_path[PATH_CAP];
    if (!join_path(root, L"\\", cfg_path, PATH_CAP)) return 0;
    size_t len = wcslen(cfg_path);
    if (len + wcslen(venv_name) + wcslen(L"\\pyvenv.cfg") + 1 >= PATH_CAP) return 0;
    wcscat(cfg_path, venv_name);
    wcscat(cfg_path, L"\\pyvenv.cfg");

    FILE *fp = _wfopen(cfg_path, L"rb");
    if (!fp) return 0;
    char buf[8192];
    size_t n = fread(buf, 1, sizeof(buf) - 1, fp);
    fclose(fp);
    buf[n] = '\0';

    char *p = buf;
    if (n >= 3 && (unsigned char)p[0] == 0xEF && (unsigned char)p[1] == 0xBB && (unsigned char)p[2] == 0xBF) {
        p += 3;
    }
    wchar_t home[PATH_CAP];
    home[0] = L'\0';
    while (*p) {
        char *line = p;
        char *end = strchr(p, '\n');
        if (end) {
            *end = '\0';
            p = end + 1;
        } else {
            p = line + strlen(line);
        }
        size_t l = strlen(line);
        while (l > 0 && (line[l - 1] == '\r' || line[l - 1] == ' ' || line[l - 1] == '\t')) {
            line[--l] = '\0';
        }
        char *s = line;
        while (*s == ' ' || *s == '\t') ++s;
        if (_strnicmp(s, "home", 4) != 0) continue;
        char *eq = strchr(s, '=');
        if (!eq) continue;
        char *val = eq + 1;
        while (*val == ' ' || *val == '\t') ++val;
        size_t vlen = strlen(val);
        while (vlen > 0 && (val[vlen - 1] == ' ' || val[vlen - 1] == '\t')) val[--vlen] = '\0';
        if (vlen > 0) {
            MultiByteToWideChar(CP_UTF8, 0, val, -1, home, PATH_CAP);
            home[PATH_CAP - 1] = L'\0';
        }
        break;
    }
    if (!home[0]) return 0;

    wchar_t candidate[PATH_CAP];
    if (join_path(home, L"\\pythonw.exe", candidate, PATH_CAP) && file_exists(candidate)) return 1;
    if (join_path(home, L"\\python.exe", candidate, PATH_CAP) && file_exists(candidate)) return 1;
    return 0;
}

static int scan_python_root(const wchar_t *root, wchar_t *out, DWORD cap) {
    wchar_t pattern[PATH_CAP];
    if (!join_path(root, L"\\Python3*", pattern, PATH_CAP)) return 0;
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return 0;
    int found = 0;
    do {
        if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) continue;
        wchar_t dir[PATH_CAP];
        if (!join_path(root, L"\\", dir, PATH_CAP)) continue;
        if (wcslen(dir) + wcslen(fd.cFileName) + 1 >= PATH_CAP) continue;
        wcscat(dir, fd.cFileName);
        wchar_t cand[PATH_CAP];
        if (join_path(dir, L"\\pythonw.exe", cand, PATH_CAP) && file_exists(cand)) {
            if (join_path(dir, L"\\pythonw.exe", out, cap)) found = 1;
            break;
        }
        if (join_path(dir, L"\\python.exe", cand, PATH_CAP) && file_exists(cand)) {
            if (join_path(dir, L"\\python.exe", out, cap)) found = 1;
            break;
        }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    return found;
}

static int find_common_python(wchar_t *out, DWORD cap) {
    wchar_t local[PATH_CAP];
    DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", local, PATH_CAP);
    if (n > 0 && n < PATH_CAP) {
        wchar_t root[PATH_CAP];
        if (join_path(local, L"\\Programs\\Python", root, PATH_CAP) && scan_python_root(root, out, cap)) {
            return 1;
        }
    }
    const wchar_t *envs[] = {L"ProgramFiles", L"ProgramFiles(x86)"};
    for (int i = 0; i < (int)(sizeof(envs) / sizeof(envs[0])); i++) {
        wchar_t root[PATH_CAP];
        n = GetEnvironmentVariableW(envs[i], root, PATH_CAP);
        if (n > 0 && n < PATH_CAP && scan_python_root(root, out, cap)) return 1;
    }
    if (scan_python_root(L"C:\\", out, cap)) return 1;
    return 0;
}

static int find_python(wchar_t *out, DWORD cap) {
    wchar_t dir[PATH_CAP];
    int has_dir = exe_dir(dir, PATH_CAP);

    const wchar_t *env = _wgetenv(L"DOC_EVAL_PYTHON");
    if (env && env[0] && file_exists(env) && wcslen(env) < cap) {
        wcscpy(out, env);
        return 1;
    }

    if (has_dir) {
        const wchar_t *venvs[] = {L".venv", L".venv_auto"};
        for (int i = 0; i < 2; i++) {
            if (!venv_base_ok(dir, venvs[i])) continue;
            wchar_t base[PATH_CAP];
            if (!join_path(dir, L"\\", base, PATH_CAP)) continue;
            if (wcslen(base) + wcslen(venvs[i]) + 1 >= PATH_CAP) continue;
            wcscat(base, venvs[i]);
            /* 优先 python.exe：部分本机 Python 缺 pythonw.exe 时其 venv 的 pythonw 转发器
             * 会报「Unable to create process」；python.exe 配合 CREATE_NO_WINDOW 同样无黑框。 */
            const wchar_t *scripts[] = {L"\\Scripts\\python.exe", L"\\Scripts\\pythonw.exe"};
            for (int j = 0; j < 2; j++) {
                wchar_t cand[PATH_CAP];
                if (join_path(base, scripts[j], cand, PATH_CAP) && file_exists(cand)) {
                    if (wcslen(cand) < cap) {
                        wcscpy(out, cand);
                        return 1;
                    }
                }
            }
        }

        const wchar_t *bundled[] = {L"\\python\\python.exe", L"\\python\\pythonw.exe"};
        for (int i = 0; i < 2; i++) {
            wchar_t cand[PATH_CAP];
            if (join_path(dir, bundled[i], cand, PATH_CAP) && file_exists(cand) && wcslen(cand) < cap) {
                wcscpy(out, cand);
                return 1;
            }
        }
    }

    const wchar_t *from_path[] = {L"pythonw.exe", L"python.exe", L"pyw.exe", L"py.exe"};
    for (int i = 0; i < (int)(sizeof(from_path) / sizeof(from_path[0])); i++) {
        DWORD n = SearchPathW(NULL, from_path[i], NULL, cap, out, NULL);
        if (n > 0 && n < cap && !contains_ci(out, L"\\WindowsApps\\") && file_exists(out)) {
            return 1;
        }
    }

    if (find_common_python(out, cap)) return 1;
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
        show_error(
            L"未检测到可用的本机 Python 3 运行环境。\n"
            L"请先安装 64 位 Python 3.9 及以上版本（推荐 Python 3.13），再重新运行软件。\n"
            L"launcher.py 会自动识别本机 Python 并准备所需依赖。");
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

    /* 标记子进程为无控制台启动，供 launcher.py 选择隐藏/转发方式 */
    SetEnvironmentVariableW(L"DOC_EVAL_WINDOWLESS", L"1");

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
