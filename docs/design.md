# Product design direction

An original incident investigation workspace with editorial typography, restrained color, high information density and clear hierarchy. Use the Awwwards dashboard/data-visualization collections as inspiration for hierarchy, motion and typography. Capture specific references and principles in the UI issue before substantial visual work. Prefer shadcn/ui primitives where suitable, Tailwind, and selective Aceternity or GSAP only for useful interactions, with accessible fallbacks.

Primary experience: incident inbox, live investigation timeline, interactive causal graph with evidence links, hypothesis panel and reviewer package. The first screen answers what failed, why, proposed change and confidence; expandable details disclose evidence, impacted dependencies, risk and validation. A textual graph view supports keyboard and mobile. Show uncertainty, partial results, explicit proposed-only status and clear review actions. Motion shows investigation progress and graph relationships. Keep loading/error/empty states intentional.

Mobile and desktop: 360px, 768px, 1440px; keyboard controls, reduced motion, contrast and screen-reader checks. Use synthetic evaluation data for visual QA. No keys or real data in screenshots. Verify end-to-end interactions and performance. See [accessibility](../ACCESSIBILITY.md).
