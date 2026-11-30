// M0.5 第二实现：只做编码 + 稀疏树 + 执行，用于与 Python 参考实现逐字节对照。
// 刻意换了算法：树用「逐层归并」而不是递归，编码用 Buffer 拼接而不是加法。
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

const H = (...parts) => {
  const h = createHash("sha256");
  for (const p of parts) h.update(p);
  return h.digest();
};
const u8 = n => Buffer.from([n]);
const u32 = n => { const b = Buffer.alloc(4); b.writeUInt32BE(n); return b; };
const u64 = n => { const b = Buffer.alloc(8); b.writeBigUInt64BE(BigInt(n)); return b; };
const u128 = n => { let v = BigInt(n); const b = Buffer.alloc(16); for (let i = 15; i >= 0; i--) { b[i] = Number(v & 255n); v >>= 8n; } return b; };
const ZERO32 = Buffer.alloc(32);

const EMPTY = [ZERO32];
for (let i = 0; i < 256; i++) EMPTY.push(H(Buffer.from([1]), EMPTY[i], EMPTY[i]));

const toBig = b => BigInt("0x" + b.toString("hex"));
const encHeader = (v, chain, h, parent, tick, txr, stater, regr, chkr, gas, prop, rnd) =>
  Buffer.concat([u8(v), u32(chain), u64(h), parent, u64(tick), txr, stater, regr, chkr, u64(gas), u32(prop), u32(rnd)]);
const encTx = (v, chain, nonce, src, dst, amount, gl, gp, data = Buffer.alloc(0)) =>
  Buffer.concat([u8(v), u32(chain), u64(nonce), src, dst, u128(amount), u64(gl), u64(gp), u32(data.length), data]);

const leafHash = (key, value) => H(Buffer.from([0]), key, H(value));
const acctKey = addr => H(Buffer.from([1]), addr);
const encAcct = (bal, nonce, code = ZERO32) => Buffer.concat([u128(bal), u64(nonce), code]);
// 递归 + 有序数组切分（与 Python 的「列表过滤」写法不同，但语义相同）
function smtRoot(leaves) {           // leaves: [BigInt key, Buffer hash][]
  const arr = [...leaves].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  const rec = (lo, hi, depth) => {
    if (lo >= hi) return EMPTY[256 - depth];
    if (depth === 256) return arr[lo][1];
    const b = BigInt(255 - depth);
    let mid = lo;
    while (mid < hi && Number((arr[mid][0] >> b) & 1n) === 0) mid++;
    return H(Buffer.from([1]), rec(lo, mid, depth + 1), rec(mid, hi, depth + 1));
  };
  return rec(0, arr.length, 0);
}

const GAS_TRANSFER = 1450, GAS_BLOCK = 30000000, COEFFICIENT = 690_000_000_000_000;

function runBlock(accounts, txs) {   // accounts: Map hex -> [bal, nonce]
  const order = [...txs].sort((a, b) => {
    const c = Buffer.compare(a.src, b.src);
    return c !== 0 ? c : a.nonce - b.nonce;
  });
  let gas = 0;
  const tids = [];
  for (const t of order) {
    if (gas + GAS_TRANSFER > GAS_BLOCK) break;
    const key = t.src.toString("hex");
    const [bal0, non] = accounts.get(key) ?? [0n, 0];
    const bal = BigInt(bal0);
    const amt = BigInt(t.amount);
    if (t.nonce !== non) continue;
    const fee = BigInt(GAS_TRANSFER) * BigInt(COEFFICIENT);  // 手续费只有一个来源：gas
    if (bal < fee) continue;                                 // 连 gas 都付不起：不进块
    accounts.set(key, [bal - fee, non + 1]);
    gas += GAS_TRANSFER;
    tids.push(H(encTx(1, t.chain, t.nonce, t.src, t.dst, t.amount, GAS_TRANSFER, COEFFICIENT)));
    if (bal - fee < amt) continue;                           // 余额不足：转账不发生，gas 不退
    const dk = t.dst.toString("hex");
    const [db0, dn] = accounts.get(dk) ?? [0n, 0];
    accounts.set(dk, [BigInt(db0) + amt, dn]);
  }
  return { gas, tids };
}

function leavesOf(accounts) {
  return [...accounts].map(([hex, [b, n]]) => {
    const addr = Buffer.from(hex, "hex");
    const k = acctKey(addr);
    return [toBig(k), leafHash(k, encAcct(b, n))];
  });
}

// ---- 对照 ----
const ROOT = new URL("../", import.meta.url);   // TRC 工程根
const vec = JSON.parse(readFileSync(new URL("docs/m0_vectors.json", ROOT), "utf8"));
const V = Object.fromEntries(vec.map(v => [v.name, v.expect]));
const S = 10n ** 18n;   // 1 TRC
const A = Buffer.from("00000000000000000000000000000000000000a1", "hex");
const B = Buffer.from("00000000000000000000000000000000000000b2", "hex");
let pass = 0, fail = 0;
const check = (name, got, want) => {
  if (got === want) { pass++; console.log("  PASS  " + name); }
  else { fail++; console.log("  FAIL  " + name + "\n        got  " + got + "\n        want " + want); }
};

check("V01 空根", smtRoot([]).toString("hex"), V.V01.state_root);
let acc = new Map([[A.toString("hex"), [1000n * S, 0]]]);
check("V02 单账户", smtRoot(leavesOf(acc)).toString("hex"), V.V02.state_root);
acc.set(B.toString("hex"), [2000n * S, 0]);
check("V03 两账户", smtRoot(leavesOf(acc)).toString("hex"), V.V03.state_root);

const acc5 = new Map([[A.toString("hex"), [1000n * S, 0]], [B.toString("hex"), [2000n * S, 0]]]);
const r5 = runBlock(acc5, [{ src: A, dst: B, amount: 100n * S, nonce: 0, chain: 7001 }]);
const root5 = smtRoot(leavesOf(acc5));
check("V05 txid", r5.tids[0].toString("hex"), V.V05.txid);
check("V05 state_root", root5.toString("hex"), V.V05.state_root);
const hdr5 = encHeader(1, 7001, 1, ZERO32, 1, r5.tids[0], root5, EMPTY[256], EMPTY[256], r5.gas, 0, 0);
check("V05 block_hash", H(hdr5).toString("hex"), V.V05.block_hash);

const g = new Map([[A.toString("hex"), [1000n * S, 0]], [B.toString("hex"), [2000n * S, 0]]]);
const root10 = smtRoot(leavesOf(g));
const hdr10 = encHeader(1, 7001, 0, ZERO32, 0, ZERO32, root10, EMPTY[256], EMPTY[256], 0, 0, 0);
check("V10 创世根", root10.toString("hex"), V.V10.state_root);
check("V10 块哈希", H(hdr10).toString("hex"), V.V10.block_hash);

// ---- 1000 块重放对照 ----
const rnd = (seed, i, mod) =>
  Number(BigInt("0x" + H(Buffer.from("seed"), seed, u64(i)).toString("hex")) % BigInt(mod));
const ACCOUNTS = Array.from({ length: 20 }, (_, i) => H(Buffer.from("acct"), Buffer.from([i])).subarray(0, 20));

function makeBlocks(n) {
  const blocks = [], nonces = new Array(20).fill(0);
  for (let b = 0; b < n; b++) {
    const txs = [];
    const count = 3 + rnd(Buffer.from("s"), b, 5);
    for (let j = 0; j < count; j++) {
      const si = rnd(Buffer.from("a"), b * 100 + j, 20);
      const di = (si + 1 + rnd(Buffer.from("d"), b * 100 + j, 19)) % 20;
      const amt = BigInt(1 + rnd(Buffer.from("m"), b * 100 + j, 500)) * S;
      txs.push({ src: ACCOUNTS[si], dst: ACCOUNTS[di], amount: amt, nonce: nonces[si], chain: 7001 });
      nonces[si]++;
    }
    blocks.push(txs);
  }
  return blocks;
}

const blocks = makeBlocks(1000);
const accounts = new Map(ACCOUNTS.map(a => [a.toString("hex"), [10000n * S, 0]]));
const cps = JSON.parse(readFileSync(new URL("m0_replay_checkpoints.json", import.meta.url), "utf8"));
let ok2 = 0, bad2 = 0;
for (let h = 1; h <= 1000; h++) {
  runBlock(accounts, blocks[h - 1]);
  if (h % 100 === 0) {
    const root = smtRoot(leavesOf(accounts)).toString("hex");
    if (root === cps[String(h)]) { ok2++; console.log("  PASS  块 " + h + "  " + root.slice(0, 16) + "…"); }
    else { bad2++; console.log("  FAIL  块 " + h + "\n        got  " + root + "\n        want " + cps[String(h)]); }
  }
}
console.log("\n第二实现：PASS " + pass + " / FAIL " + fail + "（向量）");
console.log("第二实现：PASS " + ok2 + " / FAIL " + bad2 + "（1000 块检查点）");
