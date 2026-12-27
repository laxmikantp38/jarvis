// The service's own small app. macOS gives the microphone and camera to an app, not to a script, and
// Python from python.org may not even ask for them. This asks in the assistant's name, then runs the
// keeper as its child, so the permissions cover the service. Built by `startup.py` with the system's cc.
#import <AVFoundation/AVFoundation.h>
#import <Foundation/Foundation.h>
#include <signal.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

static const int kAnswerSeconds = 60;

static void pass_on(int number) {
  signal(number, SIG_IGN);
  kill(0, number);  // the whole group: the keeper and the service stop cleanly
}

// Already answered: the block runs at once. Not answered in a minute: start without it.
static void ask(AVMediaType kind, const char *what) {
  dispatch_semaphore_t answered = dispatch_semaphore_create(0);
  [AVCaptureDevice requestAccessForMediaType:kind
                           completionHandler:^(BOOL granted) {
                             fprintf(stderr, "  %s: %s\n", what, granted ? "allowed" : "not allowed");
                             dispatch_semaphore_signal(answered);
                           }];
  dispatch_semaphore_wait(answered, dispatch_time(DISPATCH_TIME_NOW, kAnswerSeconds * NSEC_PER_SEC));
}

int main(int argc, char *argv[]) {
  if (argc < 2) return 64;
  @autoreleasepool {
    ask(AVMediaTypeAudio, "microphone");
    ask(AVMediaTypeVideo, "camera");
  }
  setpgid(0, 0);
  pid_t child;
  char *command[] = {"/bin/sh", argv[1], NULL};
  if (posix_spawn(&child, "/bin/sh", NULL, NULL, command, environ) != 0) return 71;
  signal(SIGTERM, pass_on);
  signal(SIGINT, pass_on);
  int status = 0;
  while (waitpid(child, &status, 0) < 0) {
  }
  return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
