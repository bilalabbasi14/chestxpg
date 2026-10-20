import { Link } from "react-router";

import { useApi } from "../api/context";
import { useAsync } from "../ui/useAsync";
import styles from "./Layout.module.css";

export function Header() {
  const api = useApi();
  const meta = useAsync(() => api.meta(), [api]);

  let versions: string;
  if (meta.status === "loading") {
    versions = "…";
  } else if (meta.status === "error") {
    versions = "API unreachable";
  } else {
    const { code_version, vocabulary_version, vocabulary_sha256 } = meta.data;
    const vocab = vocabulary_version ?? "unversioned";
    versions = `code ${code_version} · vocab ${vocab} · ${vocabulary_sha256.slice(0, 12)}`;
  }

  return (
    <header className={styles.header}>
      <h1 className={styles.title}>ChestXPG reviewer</h1>
      <nav className={styles.nav}>
        <Link to="/graphs">Graphs</Link>
        <Link to="/runs">Runs</Link>
      </nav>
      <span className={styles.versions}>{versions}</span>
    </header>
  );
}
