import { useEffect, useState } from "react";

export function useResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  interval = 0,
  paused = false,
) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState(false);

  useEffect(() => {
    if (paused) return;
    const controller = new AbortController();
    let timer: number | undefined;

    async function refresh() {
      try {
        const snapshot = await load(controller.signal);
        if (controller.signal.aborted) return;
        setData(snapshot);
        setError(false);
      } catch {
        if (!controller.signal.aborted) setError(true);
      } finally {
        if (interval && !controller.signal.aborted) {
          timer = window.setTimeout(() => void refresh(), interval);
        }
      }
    }

    void refresh();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [load, interval, paused]);

  return { data, error };
}
