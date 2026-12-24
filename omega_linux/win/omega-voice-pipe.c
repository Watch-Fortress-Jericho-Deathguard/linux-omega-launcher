/* omega-voice-pipe: the go-between that lets the native Linux loader talk to Omega Voice running under Proton.

   On Windows the loader starts OmegaVoice.exe --embedded --parent-pid <its pid> and then talks to it over the named pipe
   \\.\pipe\OmegaVoiceControl-<that pid>: one line of JSON out, one line of JSON back. A native Linux program can't open a
   pipe inside Wine, so this small Windows program runs beside Omega Voice in the game's Proton prefix and does it instead:

     omega-voice-pipe.exe <port> <token> <path\to\OmegaVoice.exe>

   1. starts OmegaVoice.exe --embedded --parent-pid <this program's pid> (so Omega Voice closes when this does),
   2. connects to 127.0.0.1:<port>, where the loader is listening, and sends "<token>\n" so the loader knows it's us,
   3. opens Omega Voice's pipe and sends "OK\n", or "EXIT <code>\n" / "NOPIPE\n" if Omega Voice stopped or never answered,
   4. then passes each request line from the loader to the pipe and each reply line back, until either side closes.

   The protocol is strictly request then reply, so one thread and blocking reads are enough.
   Build: omega_linux/win/build.sh (Zig's C compiler, no Windows toolchain needed). */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

static SOCKET sock = INVALID_SOCKET;

static int send_all(const char *buf, int len) {
    while (len > 0) {
        int n = send(sock, buf, len, 0);
        if (n <= 0) return 0;
        buf += n;
        len -= n;
    }
    return 1;
}

static int send_text(const char *text) { return send_all(text, (int)strlen(text)); }

/* Grow-as-needed line buffer. */
typedef struct { char *data; size_t len, cap; } Buf;

static int buf_add(Buf *b, const char *src, size_t n) {
    if (b->len + n > b->cap) {
        size_t cap = b->cap ? b->cap : 65536;
        while (cap < b->len + n) cap *= 2;
        char *p = realloc(b->data, cap);
        if (!p) return 0;
        b->data = p;
        b->cap = cap;
    }
    memcpy(b->data + b->len, src, n);
    b->len += n;
    return 1;
}

static int has_newline(const Buf *b) { return b->len && memchr(b->data, '\n', b->len) != NULL; }

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmdline, int show) {
    (void)inst; (void)prev; (void)cmdline; (void)show;
    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv || argc < 4) return 2;
    int port = _wtoi(argv[1]);
    char token[128];
    WideCharToMultiByte(CP_UTF8, 0, argv[2], -1, token, sizeof token - 2, NULL, NULL);
    const wchar_t *exe = argv[3];

    /* 1. Omega Voice, in its own folder, watching this process. */
    DWORD me = GetCurrentProcessId();
    wchar_t dir[MAX_PATH * 2], cmd[MAX_PATH * 4];
    wcsncpy(dir, exe, MAX_PATH * 2 - 1);
    dir[MAX_PATH * 2 - 1] = 0;
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;
    _snwprintf(cmd, MAX_PATH * 4, L"\"%ls\" --embedded --parent-pid %lu", exe, (unsigned long)me);
    STARTUPINFOW si = { sizeof si };
    PROCESS_INFORMATION pi = { 0 };
    BOOL started = CreateProcessW(exe, cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, slash ? dir : NULL, &si, &pi);

    /* 2. The loader. */
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa)) return 3;
    sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    struct sockaddr_in addr = { 0 };
    addr.sin_family = AF_INET;
    addr.sin_port = htons((u_short)port);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (sock == INVALID_SOCKET || connect(sock, (struct sockaddr *)&addr, sizeof addr)) {
        if (started) TerminateProcess(pi.hProcess, 1);
        return 4;
    }
    strcat(token, "\n");
    send_text(token);
    if (!started) {
        char msg[64];
        snprintf(msg, sizeof msg, "NOSTART %lu\n", (unsigned long)GetLastError());
        send_text(msg);
        return 5;
    }

    /* 3. Omega Voice's pipe: it makes the pipe a moment after it starts. Give it 15 seconds, as the loader does. */
    wchar_t pipename[96];
    _snwprintf(pipename, 96, L"\\\\.\\pipe\\OmegaVoiceControl-%lu", (unsigned long)me);
    HANDLE pipe = INVALID_HANDLE_VALUE;
    for (int i = 0; i < 150; i++) {
        DWORD code;
        if (GetExitCodeProcess(pi.hProcess, &code) && code != STILL_ACTIVE) {
            char msg[64];
            snprintf(msg, sizeof msg, "EXIT %lu\n", (unsigned long)code);
            send_text(msg);
            return 6;
        }
        pipe = CreateFileW(pipename, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, 0, NULL);
        if (pipe != INVALID_HANDLE_VALUE) break;
        if (GetLastError() == ERROR_PIPE_BUSY) WaitNamedPipeW(pipename, 1000);
        else Sleep(100);
    }
    if (pipe == INVALID_HANDLE_VALUE) {
        send_text("NOPIPE\n");
        TerminateProcess(pi.hProcess, 1);
        return 7;
    }
    send_text("OK\n");

    /* 4. Request line in, reply line out. */
    Buf req = { 0 }, rep = { 0 };
    char chunk[65536];
    for (;;) {
        req.len = 0;
        while (!has_newline(&req)) {
            int n = recv(sock, chunk, sizeof chunk, 0);
            if (n <= 0) goto done;
            if (!buf_add(&req, chunk, (size_t)n)) goto done;
        }
        DWORD wrote;
        if (!WriteFile(pipe, req.data, (DWORD)req.len, &wrote, NULL) || wrote != req.len) goto done;
        rep.len = 0;
        while (!has_newline(&rep)) {
            DWORD got = 0;
            BOOL ok = ReadFile(pipe, chunk, sizeof chunk, &got, NULL);
            if (!ok && GetLastError() != ERROR_MORE_DATA) goto done;
            if (got == 0 && ok) goto done;
            if (!buf_add(&rep, chunk, got)) goto done;
        }
        if (!send_all(rep.data, (int)rep.len)) goto done;
    }
done:
    CloseHandle(pipe);
    closesocket(sock);
    /* Omega Voice closes by itself once this process is gone; give it a moment to say goodbye on its own first. */
    if (WaitForSingleObject(pi.hProcess, 5000) == WAIT_TIMEOUT) TerminateProcess(pi.hProcess, 0);
    return 0;
}
