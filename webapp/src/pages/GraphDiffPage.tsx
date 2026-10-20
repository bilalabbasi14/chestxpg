import { useSearchParams } from "react-router";

import { useApi } from "../api/context";
import styles from "../graph/graph.module.css";
import { GraphDiffView } from "../graph/GraphDiffView";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";

/** /graphs/diff?old=&new=: two registered graphs picked from the registry, then their diff. */
export function GraphDiffPage() {
  const api = useApi();
  const [params, setParams] = useSearchParams();
  const oldId = params.get("old") ?? "";
  const newId = params.get("new") ?? "";
  const list = useAsync(() => api.graphs(), [api]);

  const choose = (name: "old" | "new", value: string) => {
    const next = new URLSearchParams(params);
    next.set(name, value);
    setParams(next);
  };

  return (
    <section>
      <h2>Graph diff</h2>
      <AsyncView state={list}>
        {({ graphs }) => {
          const ids = graphs.map((g) => g.graph_id);
          return (
            <div className={styles.pickers}>
              <Picker
                label="Old graph"
                value={oldId}
                ids={ids}
                onChange={(v) => {
                  choose("old", v);
                }}
              />
              <Picker
                label="New graph"
                value={newId}
                ids={ids}
                onChange={(v) => {
                  choose("new", v);
                }}
              />
            </div>
          );
        }}
      </AsyncView>
      {oldId === "" || newId === "" ? (
        <p className={styles.muted}>Pick two registered graphs.</p>
      ) : (
        <DiffResult oldId={oldId} newId={newId} />
      )}
    </section>
  );
}

function DiffResult({ oldId, newId }: { oldId: string; newId: string }) {
  const api = useApi();
  const state = useAsync(
    () => Promise.all([api.graph(oldId), api.graph(newId), api.graphDiff(oldId, newId)]),
    [api, oldId, newId],
  );
  return (
    <AsyncView state={state}>
      {([oldDetail, newDetail, diff]) => (
        <GraphDiffView old={oldDetail} new={newDetail} diff={diff} />
      )}
    </AsyncView>
  );
}

function Picker({
  label,
  value,
  ids,
  onChange,
}: {
  label: string;
  value: string;
  ids: string[];
  onChange: (value: string) => void;
}) {
  return (
    <label>
      {label}
      <select
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      >
        <option value="" disabled>
          choose…
        </option>
        {value !== "" && !ids.includes(value) && <option value={value}>{value} (not registered)</option>}
        {ids.map((id) => (
          <option key={id} value={id}>
            {id}
          </option>
        ))}
      </select>
    </label>
  );
}
