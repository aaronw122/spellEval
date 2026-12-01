/* Run a command as a child subreaper: orphaned descendants are re-parented to us and
 * reaped, like Docker's PID 1 bash in the SWE-bench-Live harness. Modal sandboxes run
 * their own agent as PID 1, which never reaps orphans, so "did the child exit?" tests
 * see zombies as alive. Exits with the command's status once the command itself exits.
 * Build: gcc -O2 -static -o subreaper subreaper.c */
#include <errno.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: subreaper cmd [args...]\n");
        return 2;
    }
    if (prctl(PR_SET_CHILD_SUBREAPER, 1) != 0) perror("prctl");
    pid_t child = fork();
    if (child < 0) { perror("fork"); return 2; }
    if (child == 0) {
        execvp(argv[1], argv + 1);
        perror("execvp");
        _exit(127);
    }
    for (;;) {
        int status;
        pid_t pid = waitpid(-1, &status, 0);
        if (pid < 0) {
            if (errno == EINTR) continue;
            return 1;
        }
        if (pid == child) return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
    }
}
