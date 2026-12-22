/*
 * launcher.c
 * 轻量原生启动器：不内嵌源码与依赖，只调用同目录下的 launcher.py。
 *
 * 编译（MinGW-w64，GUI 子系统，双击不弹出控制台窗口）：
 *   gcc -Os -s -municode -mwindows -o 文档评估系统.exe launcher.c -luser32
 *
 * 自动识别本机 Python 环境：
 *   1. 环境变量 DOC_EVAL_PYTHON 指定的有效解释器
 *   2. <exe 目录>\.venv_auto：读取 pyvenv.cfg 的 home，确认本机基准
 *      python.exe 存在后直接启动基准 Python，并通过 __PYVENV_LAUNCHER__ 激活
 *      虚拟环境（不依赖可能静默失败的 venv 转发器）
 *   3. <exe 目录>\python\python.exe
 *   4. PATH 中的 python.exe / pythonw.exe / py.exe / pyw.exe（跳过应用商店占位）
 *   5. 本机常见安装目录（%LOCALAPPDATA%\Programs\Python、Program Files、C:\Python3*）
 *
 * 子进程以非 0 退出码结束时，读取 launcher.py 写入的错误文件弹窗，
 * 避免隐藏控制台导致「点了没有任何反应」。
 * 锁、日志与错误文件按 exe 所在路径哈希命名（DOC_EVAL_STATE_ID），
 * 多个软件副本互不影响。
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
#define ERROR_SHOWN_STEM L"launcher_error_shown"
#define LOG_STEM L"launcher"

static wchar_t g_venv_launcher[PATH_CAP] = L"";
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

static int contains_ci(const wchar_t *text, const wchar_t *needle) {
    size_t n = wcslen(needle);
    if (n == 0) return 1;
    for (const wchar_t *p = text; *p; ++p) {
        if (_wcsnicmp(p, needle, n) == 0) return 1;
    }
    return 0;
}

/* 诊断文件所在目录：%LOCALAPPDATA%\DocEvaluator（可用 DOC_EVAL_CONFIG_DIR 覆盖） */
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

/* 计算当前副本标识：对 exe 目录路径做 FNV-1a 哈希（小写 ASCII），输出 8 位十六进制 */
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

/* 诊断文件路径：%LOCALAPPDATA%\DocEvaluator\<stem>-<副本id><suffix> */
static int state_file_path(wchar_t *out, DWORD cap, const wchar_t *stem, const wchar_t *suffix) {
    wchar_t filename[128];
    _snwprintf(filename, 128, L"%ls-%ls%ls", stem, g_state_id, suffix);
    filename[127] = L'\0';
    return state_path(out, cap, filename);
}

static void clear_state_files(void) {
    wchar_t path[PATH_CAP];
    if (state_file_path(path, PATH_CAP, ERROR_STEM, L".txt")) DeleteFileW(path);
    if (state_file_path(path, PATH_CAP, ERROR_SHOWN_STEM, L".txt")) DeleteFileW(path);
}

/* 子进程失败时显示具体错误；若 Python 已弹过窗则跳过 */
static void show_child_error(DWORD code) {
    wchar_t marker[PATH_CAP];
    if (state_file_path(marker, PATH_CAP, ERROR_SHOWN_STEM, L".txt") && file_exists(marker)) {
        return;
    }
    wchar_t err_path[PATH_CAP];
    static char buf[16384];
    size_t len = 0;
    if (state_file_path(err_path, PATH_CAP, ERROR_STEM, L".txt")) {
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
            int wn = MultiByteToWideChar(CP_UTF8, 0, buf, -1, wmsg, 16384);
            if (wn > 0) {
                MessageBoxW(NULL, wmsg, L"文档评估系统 · 启动失败", MB_OK | MB_ICONERROR);
                return;
            }
        }
    }
    wchar_t log_path[PATH_CAP];
    if (!state_file_path(log_path, PATH_CAP, LOG_STEM, L".log")) {
        wcscpy(log_path, L"%LOCALAPPDATA%\\DocEvaluator\\launcher-*.log");
    }
    static wchar_t msg[PATH_CAP + 256];
    _snwprintf(
        msg,
        PATH_CAP + 256,
        L"程序启动失败（退出码 %lu）。\n请查看日志：%ls",
        code,
        log_path
    );
    MessageBoxW(NULL, msg, L"文档评估系统 · 启动失败", MB_OK | MB_ICONERROR);
}

/*
 * 解析 <root>\<venv_name>\pyvenv.cfg：
 *   - 读取 home = ...，确认 home\python.exe（或 pythonw.exe）在本机存在；
 *   - 成功时输出基准 Python 路径，以及用于 __PYVENV_LAUNCHER__ 的 venv 入口路径。
 * 复制到其他电脑后 home 仍指向原作者路径时返回 0，跳过该虚拟环境。
 */
static int find_venv_base(
    const wchar_t *root,
    const wchar_t *venv_name,
    wchar_t *base_out,
    DWORD base_cap,
    wchar_t *launcher_out,
    DWORD launcher_cap
) {
    wchar_t cfg_path[PATH_CAP];
    if (!join_path(root, L"\\", cfg_path, PATH_CAP)) return 0;
    size_t len = wcslen(cfg_path);
    if (len + wcslen(venv_name) + wcslen(L"\\pyvenv.cfg") + 1 >= PATH_CAP) return 0;
    wcscat(cfg_path, venv_name);
    wcscat(cfg_path, L"\\pyvenv.cfg");

    FILE *fp = _wfopen(cfg_path, L"rb");
    if (!fp) return 0;
    static char buf[8192];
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

    wchar_t cand[PATH_CAP];
    int ok = 0;
    if (join_path(home, L"\\python.exe", cand, PATH_CAP) && file_exists(cand)) {
        ok = 1;
    } else if (join_path(home, L"\\pythonw.exe", cand, PATH_CAP) && file_exists(cand)) {
        ok = 1;
    }
    if (!ok || wcslen(cand) >= base_cap) return 0;
    wcscpy(base_out, cand);

    wchar_t launcher[PATH_CAP];
    if (!join_path(root, L"\\", launcher, PATH_CAP)) return 0;
    if (wcslen(launcher) + wcslen(venv_name) + wcslen(L"\\Scripts\\python.exe") + 1 >= PATH_CAP) return 0;
    wcscat(launcher, venv_name);
    wcscat(launcher, L"\\Scripts\\python.exe");
    if (wcslen(launcher) >= launcher_cap) return 0;
    wcscpy(launcher_out, launcher);
    return 1;
}

static int scan_python_children(const wchar_t *root, const wchar_t *suffix_pattern, wchar_t *out, DWORD cap) {
    wchar_t pattern[PATH_CAP];
    if (!join_path(root, suffix_pattern, pattern, PATH_CAP)) return 0;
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
        if (join_path(dir, L"\\python.exe", cand, PATH_CAP) && file_exists(cand)) {
            if (join_path(dir, L"\\python.exe", out, cap)) found = 1;
            break;
        }
        if (join_path(dir, L"\\pythonw.exe", cand, PATH_CAP) && file_exists(cand)) {
            if (join_path(dir, L"\\pythonw.exe", out, cap)) found = 1;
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
        if (join_path(local, L"\\Programs\\Python", root, PATH_CAP) &&
            scan_python_children(root, L"\\Python3*", out, cap)) {
            return 1;
        }
        if (join_path(local, L"\\uv\\python", root, PATH_CAP) &&
            scan_python_children(root, L"\\*", out, cap)) {
            return 1;
        }
    }
    const wchar_t *envs[] = {L"ProgramFiles", L"ProgramFiles(x86)"};
    for (int i = 0; i < (int)(sizeof(envs) / sizeof(envs[0])); i++) {
        wchar_t root[PATH_CAP];
        n = GetEnvironmentVariableW(envs[i], root, PATH_CAP);
        if (n > 0 && n < PATH_CAP && scan_python_children(root, L"\\Python3*", out, cap)) return 1;
    }
    if (scan_python_children(L"C:\\", L"\\Python3*", out, cap)) return 1;

    /* 用户级工具内置 Python（WorkBuddy / uv / conda 等，默认不在 PATH） */
    wchar_t profile[PATH_CAP];
    DWORD pn = GetEnvironmentVariableW(L"USERPROFILE", profile, PATH_CAP);
    if (pn > 0 && pn < PATH_CAP) {
        wchar_t root[PATH_CAP];
        if (join_path(profile, L"\\.workbuddy\\binaries\\python\\versions", root, PATH_CAP) &&
            scan_python_children(root, L"\\*", out, cap)) {
            return 1;
        }
        if (join_path(profile, L"\\.local\\share\\uv\\python", root, PATH_CAP) &&
            scan_python_children(root, L"\\*", out, cap)) {
            return 1;
        }
        const wchar_t *condas[] = {L"\\miniconda3\\python.exe", L"\\anaconda3\\python.exe"};
        for (int i = 0; i < 2; i++) {
            wchar_t cand[PATH_CAP];
            if (join_path(profile, condas[i], cand, PATH_CAP) && file_exists(cand) && wcslen(cand) < cap) {
                wcscpy(out, cand);
                return 1;
            }
        }
    }
    return 0;
}

static int find_python(wchar_t *out, DWORD cap) {
    g_venv_launcher[0] = L'\0';
    wchar_t dir[PATH_CAP];
    int has_dir = exe_dir(dir, PATH_CAP);

    const wchar_t *env = _wgetenv(L"DOC_EVAL_PYTHON");
    if (env && env[0] && file_exists(env) && wcslen(env) < cap) {
        wcscpy(out, env);
        return 1;
    }

    if (has_dir) {
        const wchar_t *venvs[] = {L".venv_auto"};
        for (int i = 0; i < 1; i++) {
            wchar_t base[PATH_CAP];
            wchar_t launcher[PATH_CAP];
            if (find_venv_base(dir, venvs[i], base, PATH_CAP, launcher, PATH_CAP)) {
                if (wcslen(base) < cap) {
                    wcscpy(out, base);
                    wcscpy(g_venv_launcher, launcher);
                    return 1;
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

    const wchar_t *from_path[] = {L"python.exe", L"pythonw.exe", L"py.exe", L"pyw.exe"};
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
    init_state_id(dir);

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

    clear_state_files();

    wchar_t python[PATH_CAP];
    if (!find_python(python, PATH_CAP) || !file_exists(python)) {
        show_error(
            L"未检测到可用的本机 Python 3 运行环境。\n"
            L"请先安装 64 位 Python 3.10 及以上版本（推荐 Python 3.13），再重新运行软件。\n"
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

    /* 标记子进程为无控制台启动与副本标识；若使用虚拟环境，用基准 Python + 激活变量绕过 venv 转发器 */
    SetEnvironmentVariableW(L"DOC_EVAL_STATE_ID", g_state_id);
    SetEnvironmentVariableW(L"DOC_EVAL_WINDOWLESS", L"1");
    if (g_venv_launcher[0]) {
        SetEnvironmentVariableW(L"__PYVENV_LAUNCHER__", g_venv_launcher);
    } else {
        SetEnvironmentVariableW(L"__PYVENV_LAUNCHER__", NULL);
    }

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
    if (code != 0) {
        show_child_error(code);
    }
    return (int)code;
}
