/* Stands in for every program in the sandbox: logs its argv and cwd, then runs the real one if listed.
   Built static by sandbox.py. A program with no entry in /oracle/real is recorded and does nothing. */
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    static char self[PATH_MAX], cwd[PATH_MAX], real[PATH_MAX + 16], rec[65536];
    ssize_t n = readlink("/proc/self/exe", self, sizeof self - 1);
    if (n <= 0) return 125;
    const char *name = strrchr(self, '/') + 1;
    if (!getcwd(cwd, sizeof cwd)) strcpy(cwd, "/");
    size_t at = (size_t)snprintf(rec, sizeof rec, "%s\x1f%s", cwd, name);
    for (int i = 1; i < argc && at + strlen(argv[i]) + 3 < sizeof rec; i++)
        at += (size_t)sprintf(rec + at, "\x1f%s", argv[i]);
    rec[at++] = '\x1e';
    int log = open("/oracle/log/exec", O_WRONLY | O_APPEND | O_CLOEXEC);
    if (log < 0 || write(log, rec, at) != (ssize_t)at) return 125;
    snprintf(real, sizeof real, "/oracle/real/%s", name);
    execv(real, argv);
    return 0;
}
