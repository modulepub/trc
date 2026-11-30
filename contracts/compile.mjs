import solc from "solc";
import fs from "node:fs";
import path from "node:path";

const src = fs.readFileSync(new URL("./src/Counter.sol", import.meta.url), "utf8");
const input = {
  language: "Solidity",
  sources: { "Counter.sol": { content: src } },
  settings: {
    optimizer: { enabled: true, runs: 200 },
    outputSelection: { "*": { "*": ["abi", "evm.bytecode.object", "evm.deployedBytecode.object"] } },
  },
};
const out = JSON.parse(solc.compile(JSON.stringify(input)));
const errors = (out.errors || []).filter((e) => e.severity === "error");
if (errors.length) {
  for (const e of errors) console.error(e.formattedMessage);
  process.exit(1);
}
const c = out.contracts["Counter.sol"].Counter;
const artifact = { contractName: "Counter", abi: c.abi, bytecode: "0x" + c.evm.bytecode.object, deployed: "0x" + c.evm.deployedBytecode.object };
fs.mkdirSync(new URL("./build/", import.meta.url), { recursive: true });
fs.writeFileSync(new URL("./build/Counter.json", import.meta.url), JSON.stringify(artifact, null, 2));
console.log("compiled Counter: init", artifact.bytecode.length / 2 - 1, "bytes, runtime", artifact.deployed.length / 2 - 1, "bytes");
