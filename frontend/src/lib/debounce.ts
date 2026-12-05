/**
 * Runs `run` once things go quiet for `wait` ms, but never later than `maxWait` ms after
 * the first call of a burst, so a steady stream of calls still gets through.
 */
export function debounceMax(run: () => void, wait: number, maxWait: number) {
  let quiet: ReturnType<typeof setTimeout> | undefined;
  let ceiling: ReturnType<typeof setTimeout> | undefined;

  const fire = () => {
    clearTimeout(quiet);
    clearTimeout(ceiling);
    quiet = ceiling = undefined;
    run();
  };

  return {
    call() {
      clearTimeout(quiet);
      quiet = setTimeout(fire, wait);
      ceiling ??= setTimeout(fire, maxWait);
    },
    cancel() {
      clearTimeout(quiet);
      clearTimeout(ceiling);
      quiet = ceiling = undefined;
    },
  };
}
