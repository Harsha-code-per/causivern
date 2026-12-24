export const RAIL_KEY = "causivern-rail";
/** From this width the open sidebar pushes the page; below it, it opens over the page. */
export const RAIL_WIDE = 1024;

/**
 * Runs before first paint (see layout.tsx) so the sidebar never flashes in the wrong state.
 * Narrow windows always start collapsed; wide ones start as the reviewer left them.
 */
export const RAIL_SCRIPT = `try{if(innerWidth<${RAIL_WIDE}||localStorage.getItem("${RAIL_KEY}")==="closed")document.documentElement.dataset.rail="closed"}catch{}`;
