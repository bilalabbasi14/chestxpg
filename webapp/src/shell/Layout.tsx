import { Outlet } from "react-router";

import { DisclaimerBar } from "./DisclaimerBar";
import { Header } from "./Header";
import styles from "./Layout.module.css";

export function Layout() {
  return (
    <>
      <DisclaimerBar />
      <Header />
      <main className={styles.main}>
        <Outlet />
      </main>
    </>
  );
}
