import { describe, expect, it, vi } from "vitest";

import { ApiError, createClient } from "./client";

function respond(body: unknown, status = 200): Response {
  return new Response(typeof body === "string" ? body : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockFetch(response: Response | Error = respond({})) {
  return vi.fn<typeof fetch>(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response),
  );
}

function urlOf(fetchFn: ReturnType<typeof mockFetch>): string {
  const [input] = fetchFn.mock.calls[0] ?? [];
  if (typeof input !== "string") {
    throw new Error("the client passes URLs as strings");
  }
  return input;
}

async function errorOf(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (e) {
    if (e instanceof ApiError) {
      return e;
    }
    throw e;
  }
  throw new Error("expected an ApiError");
}

const HASH = "a".repeat(64);

describe("API client URLs", () => {
  const cases: [string, (c: ReturnType<typeof createClient>) => Promise<unknown>, string][] = [
    ["meta", (c) => c.meta(), "/api/v1/meta"],
    ["graphs", (c) => c.graphs(), "/api/v1/graphs"],
    ["graph", (c) => c.graph("seed-v0-draft"), "/api/v1/graphs/seed-v0-draft"],
    [
      "validation",
      (c) => c.validation("seed-v0-draft"),
      "/api/v1/graphs/seed-v0-draft/validation",
    ],
    ["graphDiff", (c) => c.graphDiff("a", "b"), "/api/v1/graphs/diff?old=a&new=b"],
    ["runs", (c) => c.runs(), "/api/v1/runs"],
    ["run", (c) => c.run("demo-1"), "/api/v1/runs/demo-1"],
    ["studies", (c) => c.studies("demo-1"), "/api/v1/runs/demo-1/studies"],
    ["study", (c) => c.study("demo-1", HASH), `/api/v1/runs/demo-1/studies/${HASH}`],
    ["steps", (c) => c.steps("demo-1", HASH), `/api/v1/runs/demo-1/studies/${HASH}/steps`],
  ];

  it.each(cases)("%s requests its endpoint", async (_name, call, url) => {
    const fetchFn = mockFetch();
    await call(createClient(fetchFn));

    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(urlOf(fetchFn)).toBe(url);
  });

  it("covers every endpoint of the OpenAPI export", async () => {
    const schema = (await import("./openapi.json")).default as { paths: Record<string, unknown> };
    const templates = cases.map(([, , url]) =>
      url
        .split("?")[0]
        ?.replace("/seed-v0-draft", "/{graph_id}")
        .replace("/demo-1", "/{run}")
        .replace(`/${HASH}`, "/{study_hash}"),
    );

    expect(new Set(templates)).toEqual(new Set(Object.keys(schema.paths)));
  });
});

describe("API client path parameters", () => {
  it.each([
    ["..", "/api/v1/runs/%2E%2E"],
    [".", "/api/v1/runs/%2E"],
    ["../graphs", "/api/v1/runs/%2E%2E%2Fgraphs"],
    ["a/b", "/api/v1/runs/a%2Fb"],
    ["x?y#z", "/api/v1/runs/x%3Fy%23z"],
  ])("encodes %j so it stays one path segment", async (run, url) => {
    const fetchFn = mockFetch();
    await createClient(fetchFn).run(run);

    expect(urlOf(fetchFn)).toBe(url);
  });

  it("encodes diff query values", async () => {
    const fetchFn = mockFetch();
    await createClient(fetchFn).graphDiff("a&b", "c d");

    expect(urlOf(fetchFn)).toBe("/api/v1/graphs/diff?old=a%26b&new=c+d");
  });

  it("uses the given base URL", async () => {
    const fetchFn = mockFetch();
    await createClient(fetchFn, "http://127.0.0.1:8000/api/v1").meta();

    expect(urlOf(fetchFn)).toBe("http://127.0.0.1:8000/api/v1/meta");
  });
});

describe("API client responses and errors", () => {
  it("returns the parsed JSON body", async () => {
    const runs = { runs: [{ run: "demo-1", simulated: true, problems: [], steps_available: true }] };
    const result = await createClient(mockFetch(respond(runs))).runs();

    expect(result).toEqual(runs);
  });

  it("sends a GET that accepts JSON", async () => {
    const fetchFn = mockFetch();
    await createClient(fetchFn).meta();
    const init = fetchFn.mock.calls[0]?.[1];

    expect(init?.method).toBe("GET");
    expect(new Headers(init?.headers).get("Accept")).toBe("application/json");
  });

  it("reports 404 as not found", async () => {
    const error = await errorOf(createClient(mockFetch(respond({}, 404))).graph("nope"));

    expect(error.kind).toBe("not_found");
    expect(error.status).toBe(404);
    expect(error.url).toBe("/api/v1/graphs/nope");
  });

  it("reports other statuses as HTTP errors", async () => {
    const error = await errorOf(createClient(mockFetch(respond({}, 500))).runs());

    expect(error.kind).toBe("http");
    expect(error.status).toBe(500);
  });

  it("reports a failed request as a network error", async () => {
    const error = await errorOf(createClient(mockFetch(new TypeError("offline"))).meta());

    expect(error.kind).toBe("network");
    expect(error.status).toBeNull();
  });

  it("reports a body that is not JSON as invalid", async () => {
    const error = await errorOf(createClient(mockFetch(respond("<html>", 200))).meta());

    expect(error.kind).toBe("invalid");
  });
});
