import { Link, useLocation } from "react-router";

import { useApi } from "../api/context";
import { useAsync } from "../ui/useAsync";
import styles from "./Layout.module.css";

const SHOWCASE_ROUTES = [
  { to: "/", label: "Home", exact: true },
  { to: "/demo", label: "Demo Cases", exact: false },
  { to: "/methodology", label: "Methodology", exact: false },
  { to: "/results", label: "Results", exact: false },
  { to: "/live", label: "Live Demo", exact: false },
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
    versions = `v${code_version} · vocab ${vocab} · ${vocabulary_sha256.slice(0, 8)}`;
  }

  return (
    <header className={styles.header}>
      <Link to="/" className={styles.logo}>
        <span className={styles.logoMark}>XPG</span>
        <span className={styles.logoText}>ChestXPG</span>
      </Link>

      <nav className={styles.nav}>
        {SHOWCASE_ROUTES.map((r) => (
          <Link
            key={r.to}
            to={r.to}
            className={`${styles.navLink ?? ""} ${isActive(pathname, r.to, r.exact) ? (styles.navLinkActive ?? "") : ""}`}
          >
            {r.label}
          </Link>
        ))}
        <span className={styles.navDivider} />
        {REVIEWER_ROUTES.map((r) => (
          <Link
            key={r.to}
            to={r.to}
            className={`${styles.navLink ?? ""} ${isActive(pathname, r.to, r.exact) ? (styles.navLinkActive ?? "") : ""}`}
          >
            {r.label}
          </Link>
        ))}
      </nav>

      <span className={styles.versions}>{versions}</span>
    </header>
  );
}
