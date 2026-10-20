import { Link } from "react-router";

export function NotFoundPage() {
  return (
    <section>
      <h2>Not found</h2>
      <p>
        No such page, graph, run or study. Back to <Link to="/graphs">graphs</Link> or{" "}
        <Link to="/runs">runs</Link>.
      </p>
    </section>
  );
}
