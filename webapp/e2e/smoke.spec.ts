// End-to-end smoke test of the reviewer app (decision 0013, design §5.4, §7 step 9): the
// built frontend and the API on one localhost server, over a SIMULATED demo run.
import { expect, test, type Page } from "@playwright/test";

// The app's disclaimer (src/shell/DisclaimerBar.tsx), shown on every page (W3).
const DISCLAIMER = "Research use only — not a diagnostic device";
const SEED = "seed-v0-draft";

// The public key the demo run hashes its study IDs with (src/chestxpg/data/hashing.py).
const TEST_HASH_KEY = "chestxpg-test-key-not-secret";

/** The demo's study IDs: HMAC-SHA256 of the scenario name (scripts/demo_run.py). */
async function studyHash(scenario: string): Promise<string> {
  const encoder = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(TEST_HASH_KEY),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const digest = await crypto.subtle.sign("HMAC", key, encoder.encode(scenario));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function visit(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await expect(page.getByRole("note")).toHaveText(DISCLAIMER);
}

async function demoRun(page: Page): Promise<string> {
  const response = await page.request.get("/api/v1/runs");
  expect(response.ok()).toBe(true);
  const body = (await response.json()) as { runs: { run: string }[] };
  const [first] = body.runs;
  if (first === undefined) throw new Error("no demo run served");
  return first.run;
}

async function stepTo(page: Page, nodeId: string): Promise<void> {
  const title = page.getByRole("region", { name: "Step panel" }).getByRole("heading", { level: 3 });
  const next = page.getByRole("button", { name: "Next step" });
  for (let i = 0; i < 40; i++) {
    if ((await title.textContent())?.endsWith(`· ${nodeId}`) === true) return;
    await next.click();
  }
  throw new Error(`never reached ${nodeId}`);
}

test("graphs: the seed is DRAFT, the explorer renders and B5 is expected until P0", async ({
  page,
}) => {
  await visit(page, "/graphs");
  const row = page.getByRole("row").filter({ hasText: SEED });
  await expect(row.getByText("DRAFT", { exact: true })).toBeVisible();

  await row.getByRole("link", { name: SEED }).click();
  await expect(page).toHaveURL(new RegExp(`/graphs/${SEED}$`));
  await expect(page.getByRole("note")).toHaveText(DISCLAIMER);
  await expect(page.locator('.react-flow__node[data-id="assess_pleura"]')).toBeVisible();

  const b5 = page.getByRole("region", { name: "validation" }).getByRole("listitem").filter({
    hasText: /^B5/,
  });
  await b5.first().click();
  await expect(b5.first()).toContainText("expected until P0");
});

test("runs: the demo run is SIMULATED and its page shows the dashboard", async ({ page }) => {
  await visit(page, "/runs");
  const run = await demoRun(page);
  const row = page.getByRole("row").filter({ hasText: run });
  await expect(row.getByText("SIMULATED")).toBeVisible();

  await row.getByRole("link", { name: run }).click();
  await expect(page.getByRole("note")).toHaveText(DISCLAIMER);
  await expect(page.getByText("SIMULATED").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Coverage and traceability" })).toBeVisible();
  await expect(page.getByText("100.0% (35 / 35)").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Studies", exact: true })).toBeVisible();
});

test("right consolidation: the DECIDE step, then a report sentence and its evidence", async ({
  page,
}) => {
  const run = await demoRun(page);
  await visit(page, `/runs/${run}/studies/${await studyHash("consolidation-right-indeterminate")}`);
  await expect(page.getByText("SIMULATED").first()).toBeVisible();

  await stepTo(page, "decide_lung_right");
  const decision = page
    .getByRole("region", { name: "Step panel" })
    .getByRole("group", { name: "Decision" });
  await expect(decision.getByText("Re-read on the crop.")).toBeVisible();
  await expect(decision.getByText("chosen action: zoom_consolidation_right")).toBeVisible();
  await expect(decision.getByText("adherence: yes")).toBeVisible();
  await expect(page.locator('.react-flow__node[data-id="decide_lung_right"] [data-emphasis]')).toHaveAttribute(
    "data-emphasis",
    "current",
  );

  const report = page.getByRole("region", { name: "Report" });
  await report.getByRole("button", { name: "Possible right consolidation." }).click();
  const cited = report.locator('[data-entry-id][data-cited="true"]');
  await expect(cited.first()).toBeVisible();
  await expect(cited.first()).toContainText("CONSOLIDATION");
  await expect(page.locator('.react-flow__node[data-id="assess_lung_right"] [data-emphasis]')).toHaveAttribute(
    "data-emphasis",
    "highlighted",
  );
});

test("left effusion: the zoom_effusion_left step is present", async ({ page }) => {
  const run = await demoRun(page);
  await visit(page, `/runs/${run}/studies/${await studyHash("effusion-left-indeterminate")}`);

  const steps = page.getByRole("list", { name: "Steps" });
  await expect(steps.getByText(/· zoom_effusion_left$/)).toBeVisible();
  await expect(steps.getByText(/zoom_effusion_right/)).toHaveCount(0);
});
