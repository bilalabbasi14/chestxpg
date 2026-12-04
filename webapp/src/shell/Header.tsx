import { Link, useLocation } from "react-router";

import { useApi } from "../api/context";
import { useAsync } from "../ui/useAsync";
import styles from "./Layout.module.css";

const SHOWCASE_ROUTES = [
  { to: "/", label: "Home", exact: true },
  { to: "/demo", label: "Demo Cases", exact: false },
  { to: "/methodology", label: "Methodology", exact: false },
  { to: "/results", label: "Results", exact: false },
] as const;

const REVIEWER_ROUTES = [
  { to: "/graphs", label: "Graphs", exact: false },
  { to: "/runs", label: "Runs", exact: false },
] as const;

function isActive(pathname: string, to: string, exact: boolean): boolean {
  return exact ? pathname === to : pathname.startsWith(to);
}

export function Header() {
  const api = useApi();
  const meta = useAsync(() => api.meta(), [api]);
  const { pathname } = useLocation();

  let versions: string;
  if (meta.status === "loading") {
    versions = "…";
  } else if (meta.status === "error") {
    versions = "Offline mode";
  } else {
    const { code_version, vocabulary_version, vocabulary_sha256 } = meta.data;
    const vocab = vocabulary_version ?? "unversioned";
    versions = `code ${code_version} · vocab ${vocab} · ${vocabulary_sha256.slice(0, 12)}`;
  }

  return (
    <header className={styles.header}>
      <Link to="/" className={styles.title} style={{ textDecoration: "none", color: "inherit" }}>
        <h1 className={styles.title} style={{ margin: 0 }}>ChestXPG</h1>
      </Link>
      <nav className={styles.nav}>
        {SHOWCASE_ROUTES.map((r) => (
          <Link
            key={r.to}
            to={r.to}
            style={{ fontWeight: isActive(pathname, r.to, r.exact) ? 700 : 400 }}
          >
            {r.label}
          </Link>
        ))}
        <span style={{ color: "#d0d5dd" }}>{"|"}</span>
        {REVIEWER_ROUTES.map((r) => (
          <Link
            key={r.to}
            to={r.to}
            style={{ fontWeight: isActive(pathname, r.to, r.exact) ? 700 : 400 }}
          >
            {r.label}
          </Link>
        ))}
      </nav>
      <span className={styles.versions}>{versions}</span>
    </header>
  );
}
