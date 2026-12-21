# Product design direction

An original incident investigation workspace with editorial typography, restrained color, high information density and clear hierarchy. Use the Awwwards dashboard/data-visualization collections as inspiration for hierarchy, motion and typography. Capture specific references and principles in the UI issue before substantial visual work. Prefer shadcn/ui primitives where suitable, Tailwind, and selective Aceternity or GSAP only for useful interactions, with accessible fallbacks.

Primary experience: incident inbox, live investigation timeline, interactive causal graph with evidence links, hypothesis panel and reviewer package. The first screen answers what failed, why, proposed change and confidence; expandable details disclose evidence, impacted dependencies, risk and validation. A textual graph view supports keyboard and mobile. Show uncertainty, partial results, explicit proposed-only status and clear review actions. Motion shows investigation progress and graph relationships. Keep loading/error/empty states intentional.

Mobile and desktop: 360px, 768px, 1440px; keyboard controls, reduced motion, contrast and screen-reader checks. Use synthetic evaluation data for visual QA. No keys or real data in screenshots. Verify end-to-end interactions and performance. See [accessibility](../ACCESSIBILITY.md).

Causal chains also render as an interactive layered graph (`apps/web/components/CausalGraph.tsx` + `lib/causal-graph.ts`): each claim is a keyboard-operable toggle button ordered from root cause to symptom, selecting a node highlights its direct causal neighbors, and a polite live detail region lists its causes, effects and cited evidence anchors while focus stays on the selected node. The full textual causal chain remains below as the non-interactive fallback.

Interactive causal graph review screenshots (synthetic fixture, reduced motion): [desktop at 1440px](screenshots/causal-graph-desktop.png) and [mobile at 360px](screenshots/causal-graph-mobile.png). Claim numbers and directional references preserve recorded graph topology before selection; keyboard selection reveals the claim citations and incoming/outgoing links.
