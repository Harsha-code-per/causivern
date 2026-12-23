export const RAIL_KEY = "causivern-rail";

/** Runs before first paint (see layout.tsx) so a collapsed sidebar never flashes open. */
export const RAIL_SCRIPT = `try{if(localStorage.getItem("${RAIL_KEY}")==="closed")document.documentElement.dataset.rail="closed"}catch{}`;
