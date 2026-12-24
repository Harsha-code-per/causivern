// Unit tests for incident bundle upload and start-run proxy handlers (#84).
import test from "node:test";
import assert from "node:assert/strict";
import {
  MAX_BUNDLE_BYTES,
  handleIngestIncident,
  handleStartRun,
} from "./incident-upload.ts";

const INC_ID = "11111111-2222-3333-4444-555555555555";
const RUN_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
const KEY = "99999999-8888-7777-6666-555555555555";
const ORIGIN = "http://127.0.0.1:3000";

function makeReq(url: string, body: string | ReadableStream<Uint8Array>, extra: Record<string, string> = {}) {
  return new Request(url, {
    method: "POST",
    headers: { Origin: ORIGIN, "Content-Type": "application/json", ...extra },
    body,
    // @ts-expect-error Node fetch Request supports duplex for streamed bodies.
    duplex: body instanceof ReadableStream ? "half" : undefined,
  });
}

test("handleIngestIncident enforces CSRF, auth, and unconfigured API", async () => {
  const deps = {
    hasConfig: true,
    configuredOrigin: ORIGIN,
    authStatus: () => 200 as const,
    fetchUpstream: async () => new Response(JSON.stringify({ id: INC_ID }), { status: 201 }),
  };

  const csrf = await handleIngestIncident(
    makeReq("http://127.0.0.1:3000/api/incidents", "{}", { Origin: "https://evil.example" }),
    deps,
  );
  assert.equal(csrf.status, 403);
  assert.equal(csrf.headers.get("cache-control"), "no-store");

  const unauth = await handleIngestIncident(
    makeReq("http://127.0.0.1:3000/api/incidents", "{}"),
    { ...deps, authStatus: () => 401 },
  );
  assert.equal(unauth.status, 401);

  const offline = await handleIngestIncident(
    makeReq("http://127.0.0.1:3000/api/incidents", "{}"),
    { ...deps, hasConfig: false },
  );
  assert.equal(offline.status, 503);
});

test("handleIngestIncident rejects oversized bundles and never echoes raw content", async () => {
  let called = false;
  const deps = {
    hasConfig: true,
    configuredOrigin: ORIGIN,
    authStatus: () => 200 as const,
    fetchUpstream: async () => {
      called = true;
      return new Response(JSON.stringify({ detail: "SECRET-RAW-ECHO" }), { status: 422 });
    },
  };

  const declaredBig = await handleIngestIncident(
    makeReq("http://127.0.0.1:3000/api/incidents", "{}", {
      "Content-Length": String(MAX_BUNDLE_BYTES + 1),
    }),
    deps,
  );
  assert.equal(declaredBig.status, 413);
  assert.equal(called, false);

  const secretPayload = "NOT_JSON_WITH_FAKE_SECRET_MARKER_XYZ";
  const badJson = await handleIngestIncident(
    makeReq("http://127.0.0.1:3000/api/incidents", secretPayload),
    deps,
  );
  assert.equal(badJson.status, 400);
  assert.equal((await badJson.text()).includes("SECRET_MARKER"), false);
  assert.equal(called, false);

  const upstreamErr = await handleIngestIncident(
    makeReq("http://127.0.0.1:3000/api/incidents", '{"schema_version":"1.0"}'),
    deps,
  );
  assert.equal(upstreamErr.status, 422);
  assert.equal((await upstreamErr.text()).includes("SECRET-RAW-ECHO"), false);
});

test("handleIngestIncident forwards valid JSON bundle and returns safe id", async () => {
  const seen: { path: string; body: unknown }[] = [];
  const res = await handleIngestIncident(
    makeReq("http://127.0.0.1:3000/api/incidents", '{"schema_version":"1.0","records":[]}'),
    {
      hasConfig: true,
      configuredOrigin: ORIGIN,
      authStatus: () => 200,
      fetchUpstream: async (path, init) => {
        seen.push({ path, body: init.body });
        return new Response(JSON.stringify({ id: INC_ID, extra: "ignored" }), { status: 201 });
      },
    },
  );
  assert.equal(res.status, 201);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.deepEqual(await res.json(), { id: INC_ID });
  assert.equal(seen[0].path, "/incidents");
  assert.equal(new TextDecoder().decode(seen[0].body as Uint8Array), '{"schema_version":"1.0","records":[]}');
});

test("handleIngestIncident passes a zip on untouched and refuses other binary files", async () => {
  const seen: RequestInit[] = [];
  const deps = {
    hasConfig: true,
    configuredOrigin: ORIGIN,
    authStatus: () => 200 as const,
    fetchUpstream: async (_path: string, init: RequestInit) => {
      seen.push(init);
      return new Response(JSON.stringify({ id: INC_ID }), { status: 201 });
    },
  };
  const send = (bytes: Uint8Array<ArrayBuffer>) =>
    handleIngestIncident(new Request("http://127.0.0.1:3000/api/incidents", { method: "POST", headers: { origin: ORIGIN }, body: bytes }), deps);
  const zip = new Uint8Array([0x50, 0x4b, 3, 4, 0xff, 0xfe, 0]);
  assert.equal((await send(zip)).status, 201);
  assert.deepEqual(seen[0].body, zip);
  assert.equal((await send(new Uint8Array([0xff, 0xd8, 0xff]))).status, 400);
  assert.equal(seen.length, 1);
});

test("handleStartRun enforces CSRF, UUID, auth, idempotency key, and forwards cleanly", async () => {
  const seen: { path: string; body: unknown }[] = [];
  const deps = {
    hasConfig: true,
    configuredOrigin: ORIGIN,
    authStatus: () => 200 as const,
    fetchUpstream: async (path: string, init: RequestInit) => {
      seen.push({ path, body: init.body });
      return new Response(
        JSON.stringify({ id: RUN_ID, state: "awaiting_review", revision: 1 }),
        { status: 202 },
      );
    },
  };

  assert.equal(
    (
      await handleStartRun(
        makeReq("http://127.0.0.1:3000/api/incidents/bad/runs", JSON.stringify({ idempotency_key: KEY })),
        "bad",
        deps,
      )
    ).status,
    400,
  );
  assert.equal(
    (
      await handleStartRun(
        makeReq(
          `http://127.0.0.1:3000/api/incidents/${INC_ID}/runs`,
          JSON.stringify({ idempotency_key: KEY }),
          { Origin: "https://evil.example" },
        ),
        INC_ID,
        deps,
      )
    ).status,
    403,
  );
  assert.equal(
    (
      await handleStartRun(
        makeReq(`http://127.0.0.1:3000/api/incidents/${INC_ID}/runs`, JSON.stringify({ idempotency_key: "nope" })),
        INC_ID,
        deps,
      )
    ).status,
    422,
  );
  assert.equal(
    (
      await handleStartRun(
        makeReq(`http://127.0.0.1:3000/api/incidents/${INC_ID}/runs`, JSON.stringify({ idempotency_key: KEY })),
        INC_ID,
        { ...deps, authStatus: () => 401 },
      )
    ).status,
    401,
  );

  const ok = await handleStartRun(
    makeReq(`http://127.0.0.1:3000/api/incidents/${INC_ID}/runs`, JSON.stringify({ idempotency_key: KEY })),
    INC_ID,
    deps,
  );
  assert.equal(ok.status, 202);
  assert.equal(ok.headers.get("cache-control"), "no-store");
  assert.deepEqual(await ok.json(), { id: RUN_ID, state: "awaiting_review", revision: 1 });
  assert.deepEqual(seen[0], {
    path: `/incidents/${INC_ID}/runs`,
    body: JSON.stringify({ idempotency_key: KEY }),
  });
});

test("streamed oversized and invalid UTF-8 bundles never reach upstream", async () => {
  const deps = { hasConfig: true, configuredOrigin: ORIGIN, authStatus: () => 200 as const,
    fetchUpstream: async () => { throw new Error("unexpected upstream"); } };
  for (const [bytes, expected] of [[new Uint8Array(MAX_BUNDLE_BYTES + 1), 413], [new Uint8Array([123, 34, 120, 34, 58, 34, 255, 34, 125]), 400]] as const) {
    const stream = new ReadableStream<Uint8Array>({ start(controller) { controller.enqueue(bytes); controller.close(); } });
    assert.equal((await handleIngestIncident(makeReq(ORIGIN + "/api/incidents", stream), deps)).status, expected);
  }
});

test("start-run conflict recovers a stored run but preserves in-progress retry", async () => {
  const path = ORIGIN + "/api/incidents/" + INC_ID + "/runs";
  const body = JSON.stringify({ idempotency_key: KEY });
  const deps = {
    hasConfig: true, configuredOrigin: ORIGIN, authStatus: () => 200 as const,
    fetchUpstream: async (url: string, init: RequestInit) => {
      if (init.method === "POST") return new Response("{}", { status: 409 });
      assert.equal(url, "/incidents/" + INC_ID + "/runs?limit=1");
      return new Response(JSON.stringify([{ id: RUN_ID, state: "awaiting_review", revision: 1 }]));
    },
  };
  const recovered = await handleStartRun(makeReq(path, body), INC_ID, deps);
  assert.equal(recovered.status, 200);
  assert.equal((await recovered.json()).id, RUN_ID);
  const running = await handleStartRun(makeReq(path, body), INC_ID, {
    ...deps,
    fetchUpstream: async () => new Response("{}", { status: 409, headers: { "Retry-After": "1" } }),
  });
  assert.equal(running.status, 409);
  assert.match((await running.json()).detail, /Retry with the same request key/);
});

test("a run starts in the background, and a conflict may find it still investigating", async () => {
  let prefer: string | null = null;
  let conflict = false;
  const running = { id: RUN_ID, state: "investigating", revision: 1 };
  const start = () =>
    handleStartRun(
      makeReq(`http://127.0.0.1:3000/api/incidents/${INC_ID}/runs`, JSON.stringify({ idempotency_key: KEY })),
      INC_ID,
      {
        hasConfig: true,
        configuredOrigin: ORIGIN,
        authStatus: () => 200,
        fetchUpstream: async (_path, init) => {
          if (init?.method !== "POST") return Response.json([running]);
          prefer = new Headers(init.headers).get("prefer");
          return conflict ? new Response("{}", { status: 409 }) : Response.json(running, { status: 202 });
        },
      },
    );
  assert.deepEqual([(await start()).status, prefer], [202, "respond-async"]);
  conflict = true;
  const joined = await start();
  assert.deepEqual([joined.ok, ((await joined.json()) as { state: string }).state], [true, "investigating"]);
});
