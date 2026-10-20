import { useEffect, useState, type DependencyList } from "react";

export type AsyncState<T> =
  | { status: "loading" }
  | { status: "ok"; data: T }
  | { status: "error"; error: unknown };

interface Settled<T> {
  deps: DependencyList;
  state: AsyncState<T>;
}

function sameDeps(a: DependencyList, b: DependencyList): boolean {
  return a.length === b.length && a.every((value, i) => Object.is(value, b[i]));
}

/** Runs `load` when `deps` change. Until its result arrives for the current `deps`, the
 * state is loading; a result for earlier deps is dropped. */
export function useAsync<T>(load: () => Promise<T>, deps: DependencyList): AsyncState<T> {
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  useEffect(() => {
    let current = true;
    load().then(
      (data) => {
        if (current) setSettled({ deps, state: { status: "ok", data } });
      },
      (error: unknown) => {
        if (current) setSettled({ deps, state: { status: "error", error } });
      },
    );
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the caller lists load's inputs
  }, deps);
  if (settled === null || !sameDeps(settled.deps, deps)) {
    return { status: "loading" };
  }
  return settled.state;
}
