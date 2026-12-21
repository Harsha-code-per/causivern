// Run with: pnpm --filter @causivern/web test (Node built-in test runner).
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  act,
  create,
  type ReactTestInstance,
  type ReactTestRenderer,
} from "react-test-renderer";
import ts from "typescript";
import type { ApprovalPackage, Claim } from "./contracts.generated.ts";
import {
  buildCausalGraph,
  connectedNodeIds,
  selectedNodeDetail,
  toggleSelectedNode,
} from "./causal-graph.ts";

const here = dirname(fileURLToPath(import.meta.url));
const fixtures = JSON.parse(
  readFileSync(join(here, "workspace-fixtures.json"), "utf8"),
) as { packages: ApprovalPackage[] };
const ready = fixtures.packages[0];

const compiled = new Map<string, { exports: Record<string, unknown> }>();

function resolveLocal(specifier: string, fromFile: string): string {
  const base = resolve(dirname(fromFile), specifier);
  for (const candidate of [
    base,
    `${base}.tsx`,
    `${base}.ts`,
    join(base, "index.tsx"),
    join(base, "index.ts"),
  ]) {
    if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
  }
  throw new Error(`Cannot resolve ${specifier} from ${fromFile}`);
}

function loadTsx(filePath: string): Record<string, unknown> {
  const cached = compiled.get(filePath);
  if (cached) return cached.exports;
  const output = ts.transpileModule(readFileSync(filePath, "utf8"), {
    fileName: filePath,
    compilerOptions: {
      jsx: ts.JsxEmit.ReactJSX,
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
  }).outputText;
  const moduleRecord = { exports: {} as Record<string, unknown> };
  compiled.set(filePath, moduleRecord);
  const baseRequire = createRequire(filePath);
  const localRequire = (specifier: string) => {
    if (specifier.startsWith(".")) {
      return loadTsx(resolveLocal(specifier, filePath));
    }
    return baseRequire(specifier);
  };
  const evaluate = new Function("require", "module", "exports", output) as (
    require: (specifier: string) => unknown,
    module: { exports: Record<string, unknown> },
    exports: Record<string, unknown>,
  ) => void;
  try {
    evaluate(localRequire, moduleRecord, moduleRecord.exports);
  } catch (error) {
    compiled.delete(filePath);
    throw error;
  }
  return moduleRecord.exports;
}

function branchingPackage(): ApprovalPackage {
  const clone = JSON.parse(JSON.stringify(ready)) as ApprovalPackage;
  const diagnosis = clone.diagnosis;
  assert.ok(diagnosis?.root_cause, "fixture must include a root cause claim");
  const root = diagnosis.root_cause;
  const symptom = diagnosis.symptom;
  const intermediate = {
    id: "00000000-0000-0000-0000-000000000123",
    statement: "Extract worker exceeded memory while buffering the batch",
    evidence_ids: root.evidence_ids,
  };
  diagnosis.causal_claims = [intermediate];
  diagnosis.causal_chain = [
    {
      cause_claim_id: root.id,
      effect_claim_id: intermediate.id,
      evidence_ids: [...root.evidence_ids],
    },
    {
      cause_claim_id: intermediate.id,
      effect_claim_id: symptom.id,
      evidence_ids: [...symptom.evidence_ids],
    },
  ];
  return clone;
}

test("buildCausalGraph layers valid claims from root cause to symptom", () => {
  const graph = buildCausalGraph(ready);
  const root = ready.diagnosis?.root_cause;
  const symptom = ready.diagnosis?.symptom;
  assert.ok(root && symptom);

  assert.equal(graph.nodes.length, 2);
  assert.equal(graph.edges.length, 1);
  assert.deepEqual(
    graph.layers.map((layer) => layer.map((node) => node.role)),
    [["Root cause"], ["Symptom"]],
  );
  const rootNode = graph.nodes.find((node) => node.id === root.id);
  const symptomNode = graph.nodes.find((node) => node.id === symptom.id);
  assert.equal(rootNode?.layer, 0);
  assert.equal(symptomNode?.layer, 1);
  assert.equal(graph.edges[0].cause_claim_id, root.id);
  assert.equal(graph.edges[0].effect_claim_id, symptom.id);
  assert.deepEqual(graph.edges[0].evidence_ids, ready.diagnosis?.causal_chain?.[0].evidence_ids);
});

test("buildCausalGraph places intermediate causes between root cause and symptom", () => {
  const pkg = branchingPackage();
  const diagnosis = pkg.diagnosis;
  assert.ok(diagnosis?.root_cause);
  const root = diagnosis.root_cause;
  const symptom = diagnosis.symptom;
  const intermediate = diagnosis.causal_claims?.[0];
  assert.ok(intermediate);
  const unrelated: Claim = {
    id: "00000000-0000-0000-0000-000000000124",
    statement: "Unrelated claim that is not linked",
    evidence_ids: root.evidence_ids,
  };
  diagnosis.causal_claims = [intermediate, unrelated];

  const graph = buildCausalGraph(pkg);
  assert.deepEqual(
    graph.layers.map((layer) => layer.map((node) => node.role)),
    [
      ["Root cause", "Intermediate cause"],
      ["Intermediate cause"],
      ["Symptom"],
    ],
  );
  assert.deepEqual(graph.layers.map((layer) => layer.map((node) => node.id)), [[root.id, unrelated.id], [intermediate.id], [symptom.id]]);
  const detail = selectedNodeDetail(graph, intermediate.id);
  assert.equal(detail?.incoming.length, 1);
  assert.equal(detail?.outgoing.length, 1);
  assert.equal(detail?.incoming[0].cause_claim_id, root.id);
  assert.equal(detail?.outgoing[0].effect_claim_id, symptom.id);
  const connected = [...connectedNodeIds(graph, intermediate.id)].sort();
  assert.ok(!connected.includes(unrelated.id));
  assert.deepEqual(connected, [root.id, intermediate.id, symptom.id].sort());
});

test("buildCausalGraph preserves recorded links even when role ordering differs", () => {
  const pkg = branchingPackage();
  const diagnosis = pkg.diagnosis;
  assert.ok(diagnosis?.root_cause);
  const intermediate = diagnosis.causal_claims?.[0];
  assert.ok(intermediate);
  const rootId = diagnosis.root_cause.id;
  const symptomId = diagnosis.symptom.id;
  diagnosis.causal_chain = [
    {
      cause_claim_id: intermediate.id,
      effect_claim_id: rootId,
      evidence_ids: [...diagnosis.root_cause.evidence_ids],
    },
    {
      cause_claim_id: rootId,
      effect_claim_id: symptomId,
      evidence_ids: [...diagnosis.symptom.evidence_ids],
    },
  ];

  const graph = buildCausalGraph(pkg);
  const rootNode = graph.nodes.find((node) => node.id === rootId);
  assert.equal(rootNode?.layer, 1);
  assert.equal(graph.edges.length, 2);
  assert.equal(graph.edges[0].cause_claim_id, intermediate.id);
  assert.equal(graph.edges[0].effect_claim_id, rootId);
  assert.deepEqual(
    graph.layers.map((layer) => layer.map((node) => node.role)),
    [["Intermediate cause"], ["Root cause"], ["Symptom"]],
  );
  assert.equal(selectedNodeDetail(graph, rootId)?.incoming.length, 1);
});

test("selection toggles off when the active node is selected again", () => {
  const pkg = branchingPackage();
  const graph = buildCausalGraph(pkg);
  const first = graph.nodes[0].id;
  const second = graph.nodes[1].id;
  assert.equal(toggleSelectedNode(null, first), first);
  assert.equal(toggleSelectedNode(first, second), second);
  assert.equal(toggleSelectedNode(first, first), null);
  assert.equal(selectedNodeDetail(graph, null), null);
  assert.equal(selectedNodeDetail(graph, "missing"), null);
});

test("interactive causal graph renders keyboard-operable nodes and a live detail region", () => {
  const pkg = branchingPackage();
  const graph = buildCausalGraph(pkg);
  const component = loadTsx(
    join(here, "..", "components", "CausalGraph.tsx"),
  ).InteractiveCausalGraph as React.ComponentType<{
    graph: ReturnType<typeof buildCausalGraph>;
    evidenceIndexes: Record<string, number>;
  }>;
  const html = renderToStaticMarkup(
    React.createElement(component, {
      graph,
      evidenceIndexes: Object.fromEntries(
        (pkg.evidence ?? []).map((item, index) => [item.id, index + 1]),
      ),
    }),
  );

  assert.match(html, /<section aria-labelledby="causal-graph-title" class="causal-graph">/);
  assert.match(html, /<h3 id="causal-graph-title"[^>]*>Interactive causal graph<\/h3>/);
  assert.match(html, /id="causal-graph-help"/);
  assert.match(html, /aria-label="Causal layer 1 of 3"/);
  assert.match(html, /aria-label="Causal layer 3 of 3"/);
  assert.equal((html.match(/aria-pressed="false"/g) ?? []).length, 3);
  assert.equal((html.match(/aria-controls="causal-detail"/g) ?? []).length, 3);
  assert.equal((html.match(/aria-describedby="causal-graph-help"/g) ?? []).length, 3);
  assert.match(html, /id="causal-detail" class="causal-detail" aria-live="polite"/);
  assert.match(html, /No claim selected\./);
  assert.doesNotMatch(html, /leads to<\/p>/);
  assert.match(html, /Layer 2/);
  assert.match(html, /To claim 2/);
  assert.match(html, /From claim 1/);
  assert.match(html, /Extract worker exceeded memory while buffering the batch/);
  assert.doesNotMatch(html, /role="alert"/);
});

test("clicking a claim node updates selection and detail, and clicking again clears it", () => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  const pkg = branchingPackage();
  const graph = buildCausalGraph(pkg);
  const component = loadTsx(
    join(here, "..", "components", "CausalGraph.tsx"),
  ).InteractiveCausalGraph as React.ComponentType<{
    graph: ReturnType<typeof buildCausalGraph>;
    evidenceIndexes: Record<string, number>;
  }>;
  let renderer: ReactTestRenderer;
  act(() => {
    renderer = create(
      React.createElement(component, {
        graph,
        evidenceIndexes: Object.fromEntries(
          (pkg.evidence ?? []).map((item, index) => [item.id, index + 1]),
        ),
      }),
    );
  });

  const buttons = renderer!.root.findAllByType("button");
  assert.equal(buttons.length, 3);
  const intermediateButton = buttons.find((button) =>
    button
      .findAllByType("span")
      .some((span) =>
        span.children.join("").includes("Intermediate cause"),
      ),
  );
  assert.ok(intermediateButton);
  const detailText = () => {
    const textOf = (node: ReactTestInstance): string =>
      node.children
        .map((child) => (typeof child === "string" ? child : textOf(child)))
        .join(" ");
    return textOf(renderer!.root.findByProps({ id: "causal-detail" }));
  };

  assert.match(detailText(), /No claim selected\./);
  act(() => {
    intermediateButton.props.onClick();
  });
  assert.equal(
    buttons.filter((button) => button.props["aria-pressed"] === true).length,
    1,
  );
  assert.equal(intermediateButton.props["aria-pressed"], true);
  assert.match(
    detailText(),
    /Extract worker exceeded memory while buffering the batch/,
  );
  assert.match(detailText(), /Caused by/);
  assert.match(detailText(), /Leads to/);
  const expectedEvidence = graph.nodes.find((node) => node.role === "Intermediate cause")!.evidence_ids[0];
  assert.ok(renderer!.root.findByProps({id: "causal-detail"}).findAllByType("a").some((link) => link.props.href === "#ev-" + expectedEvidence));
  assert.match(detailText(), /extract_orders exceeded its 2Gi memory limit/);
  assert.match(detailText(), /orders-load failed in run 88/);

  act(() => {
    intermediateButton.props.onClick();
  });
  assert.equal(
    buttons.filter((button) => button.props["aria-pressed"] === true).length,
    0,
  );
  assert.match(detailText(), /No claim selected\./);
});
