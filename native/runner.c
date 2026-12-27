// Keep process accounting independent of the scanner and Python interpreter.
#define _GNU_SOURCE
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static int failure(const char *op) {
  perror(op);
  return 125;
}

static int measure(char **argv) {
  // Open the side channel before fork. Never expose it to the target.
  int fd = open(argv[2], O_WRONLY | O_TRUNC | O_CLOEXEC | O_NOFOLLOW);
  if (fd < 0)
    return failure("open");
  struct timespec begin, end;
  if (clock_gettime(CLOCK_MONOTONIC, &begin))
    return failure("clock");
  pid_t pid = fork();
  if (pid < 0)
    return failure("fork");
  if (pid == 0) {
    execvp(argv[3], argv + 3);
    perror("execvp");
    _exit(127);
  }
  int status = 0;
  struct rusage usage = {0};
  while (wait4(pid, &status, 0, &usage) < 0)
    if (errno != EINTR)
      return failure("wait4");
  if (clock_gettime(CLOCK_MONOTONIC, &end))
    return failure("clock");
  if (!WIFEXITED(status))
    return WIFSIGNALED(status) ? 128 + WTERMSIG(status) : 125;
  if (WEXITSTATUS(status))
    return WEXITSTATUS(status);
  long long nanoseconds =
      (long long)(end.tv_sec - begin.tv_sec) * 1000000000LL + end.tv_nsec -
      begin.tv_nsec;
  long long cpu_us =
      ((long long)usage.ru_utime.tv_sec + usage.ru_stime.tv_sec) * 1000000LL +
      usage.ru_utime.tv_usec + usage.ru_stime.tv_usec;
  if (dprintf(fd, "%ld %lld %lld\n", usage.ru_maxrss, nanoseconds, cpu_us) <
          0 ||
      close(fd))
    return failure("metrics");
  return 0;
}

static int chrome(char **argv) {
  // The browser requires fd 3 for input and fd 4 for output. Both sources
  // must be duplicated before either descriptor is replaced.
  int r = fcntl(atoi(argv[2]), F_DUPFD_CLOEXEC, 5);
  int w = fcntl(atoi(argv[3]), F_DUPFD_CLOEXEC, 5);
  if (r < 0 || w < 0 || dup2(r, 3) < 0 || dup2(w, 4) < 0)
    return failure("pipe");
  for (int i = 2; i <= 3; ++i)
    if (atoi(argv[i]) > 4)
      close(atoi(argv[i]));
  execv(argv[4], argv + 4);
  return failure("execv");
}

int main(int argc, char **argv) {
  if (argc >= 4 && !strcmp(argv[1], "measure"))
    return measure(argv);
  if (argc >= 5 && !strcmp(argv[1], "chrome"))
    return chrome(argv);
  return 2;
}
