// 编译 GC 合约：solc 0.8.26，optimizer runs 1 + viaIR + paris，产出 build/*.json。
// TRC 的合约 runtime 上限 24,576 字节（EVM 常量），超了直接在编译期失败。
import solc from "solc";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
// GC 合约的唯一源码目录在文档工程；部署工程只读这一份，避免多副本漂移。
const SRC = process.env.GC_CONTRACT_SRC
  || path.resolve(HERE, "../../modulepub.github.io/docs/blockchain/gc/contracts");
const OUT = path.join(HERE, "build");
const MAX_CODE = 24576;

const files = fs.readdirSync(SRC).filter((f) => f.endsWith(".sol")).sort();
const sources = {};
for (const f of files) sources[f] = { content: fs.readFileSync(path.join(SRC, f), "utf8") };

const input = {
  language: "Solidity",
  sources,
  settings: {
    optimizer: { enabled: true, runs: 1 },
    viaIR: true,
    evmVersion: "paris",
    outputSelection: {
      "*": {
        "*": [
          "abi",
          "evm.bytecode.object",
          "evm.deployedBytecode.object",
          "evm.deployedBytecode.immutableReferences",
        ],
      },
    },
  },
};

const out = JSON.parse(solc.compile(JSON.stringify(input), {
  import: (p) => {
    const name = p.replace(/^\.\//, "");
    if (sources[name]) return { contents: sources[name].content };
    return { error: "not found: " + p };
  },
}));

const errors = (out.errors || []).filter((e) => e.severity === "error");
if (errors.length) {
  for (const e of errors) console.error(e.formattedMessage);
  process.exit(1);
}

fs.mkdirSync(OUT, { recursive: true });
let failed = false;
const rows = [];
for (const [file, contracts] of Object.entries(out.contracts || {})) {
  for (const [name, c] of Object.entries(contracts)) {
    // 接口 / 抽象合约没有字节码，不产出 artifact
    if (!c.evm || !c.evm.bytecode || !c.evm.bytecode.object) continue;
    const init = "0x" + c.evm.bytecode.object;
    const runtime = "0x" + c.evm.deployedBytecode.object;
    const runtimeSize = (runtime.length - 2) / 2;
    const artifact = {
      contractName: name,
      source: file,
      abi: c.abi,
      bytecode: init,
      deployed: runtime,
      runtimeSize,
      // 构造期写入的 immutable 槽位；浏览器按这些位置核对链上 runtime，
      // 避免把“同长度但不同代码”的合约套上别人的名字。
      immutableReferences: c.evm.deployedBytecode.immutableReferences || {},
    };
    fs.writeFileSync(path.join(OUT, name + ".json"), JSON.stringify(artifact, null, 2));
    rows.push([name, init.length / 2 - 1, runtimeSize]);
    if (runtimeSize > MAX_CODE) {
      console.error(`ERROR ${name}: runtime ${runtimeSize} > ${MAX_CODE}`);
      failed = true;
    }
  }
}

rows.sort((a, b) => b[2] - a[2]);
console.log("contract".padEnd(20), "init".padStart(8), "runtime".padStart(9), "left".padStart(8));
for (const [name, init, runtime] of rows) {
  console.log(name.padEnd(20), String(init).padStart(8), String(runtime).padStart(9),
    String(MAX_CODE - runtime).padStart(8));
}
if (failed) process.exit(1);
console.log(`\ncompiled ${rows.length} contracts -> ${OUT}`);
