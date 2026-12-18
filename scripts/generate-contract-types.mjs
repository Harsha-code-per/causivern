import { readFile, writeFile } from "node:fs/promises";
import { compile } from "json-schema-to-typescript";

const source = new URL("../packages/contracts/schema/v1.json", import.meta.url);
const target = new URL("../apps/web/lib/contracts.generated.ts", import.meta.url);
const schema = JSON.parse(await readFile(source, "utf8"));
const output = await compile(schema, "ContractCatalog", {
  bannerComment: "// Generated from packages/contracts/schema/v1.json. Do not edit.",
  unreachableDefinitions: true,
});
if (process.argv.includes("--check")) {
  if ((await readFile(target, "utf8")) !== output) {
    throw new Error("Contract types are stale. Run pnpm contracts:generate.");
  }
} else {
  await writeFile(target, output);
}
