/**
 * Runs `run` one at a time. Calls while it is busy become one more run right after it, so a busy stream of
 * events never piles up requests, and the last call always gets a fresh answer.
 */
export function oneAtATime(run: () => Promise<void>): () => Promise<void> {
  let busy: Promise<void> | null = null;
  let again = false;
  const go = async () => {
    do {
      again = false;
      await run();
    } while (again);
  };
  return () => {
    if (busy) {
      again = true;
      return busy;
    }
    busy = go().finally(() => {
      busy = null;
    });
    return busy;
  };
}
