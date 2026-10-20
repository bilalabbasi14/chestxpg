import type { ReactNode } from "react";

import { ApiError } from "../api/client";
import { NotFoundPage } from "../pages/NotFoundPage";
import styles from "./ui.module.css";
import type { AsyncState } from "./useAsync";

export function AsyncView<T>({
  state,
  children,
}: {
  state: AsyncState<T>;
  children: (data: T) => ReactNode;
}) {
  if (state.status === "loading") {
    return <p>Loading…</p>;
  }
  if (state.status === "ok") {
    return <>{children(state.data)}</>;
  }
  const { error } = state;
  if (error instanceof ApiError && error.kind === "not_found") {
    return <NotFoundPage />;
  }
  return (
    <div className={styles.error} role="alert">
      <strong>Could not load</strong>
      {error instanceof ApiError ? (
        <>
          {" "}
          <code>{error.url}</code>: {error.message}
        </>
      ) : (
        <>: {String(error)}</>
      )}
    </div>
  );
}
