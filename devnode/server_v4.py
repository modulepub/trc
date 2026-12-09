"""TRC v4.4 devnode：HTTP + RPC + DID 解析（version = 2）。

    python devnode/server_v4.py            # 默认 127.0.0.1:8790
    POST /rpc                              # 与 v1 同一套方法名，账户换成 DID
    GET  /did/{did}                        # did-trc-method.md §3 的解析接口
    GET  /contract/{did}/code              # runtime 字节码下载
    GET  /contract/{did}/source            # Solidity 源码下载（build 产物能核对时）
    GET  /contract/{did}/artifact          # ABI / bytecode / immutableReferences
    GET  /health

节点不再自带 HTML 浏览页；浏览器前端在 uniapp-trc/。链状态落在
devnode/chain-v4.json，验证者种子落在 devnode/genesis-v4-key.json，两者都在
.gitignore 里，不入库。
"""

import argparse
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import chain_v4

LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    chain = None

    def _send(self, code, body, ctype="application/json", extra=None):
        raw = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self._send(204, b"", extra={"Access-Control-Allow-Headers": "Content-Type",
                                    "Access-Control-Allow-Methods": "GET, POST, OPTIONS"})

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            c = self.chain
            return self._send(200, json.dumps(
                {"ok": True, "chain_id": c.status()["chain_id"],
                 "version": c.status()["version"], "height": c.height},
                ensure_ascii=False))
        if path.startswith("/did/"):
            did = unquote(path[len("/did/"):])
            with LOCK:
                res = self.chain.did_document(did)
            return self._send(200, json.dumps(res, ensure_ascii=False),
                              "application/did+ld+json")
        if path == "/":
            return self._send(404, json.dumps({
                "error": "ui removed",
                "frontend": "uniapp-trc",
                "rpc": "/rpc",
            }, ensure_ascii=False))
        if path.startswith("/contract/"):
            rest = unquote(path[len("/contract/"):])
            parts = rest.rsplit("/", 1)
            if len(parts) == 2 and parts[1] in ("code", "source", "artifact"):
                with LOCK:
                    res = self.chain.contract_download(parts[0], parts[1])
                if "error" in res:
                    return self._send(404, json.dumps({"error": res["error"]}))
                filename = res["filename"]
                ascii_name = "".join(ch if ord(ch) < 128 and ch not in '"\\' else "_"
                                     for ch in filename)
                return self._send(200, res["bytes"], res["ctype"], {
                    "Content-Disposition":
                        f'attachment; filename="{ascii_name}"; '
                        f"filename*=UTF-8''{quote(filename)}",
                    "Cache-Control": "no-store",
                })
        if path == "/status":
            with LOCK:
                return self._send(200, json.dumps(self.chain.status(), ensure_ascii=False))
        self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path == "/eth":
            try:
                n = int(self.headers.get("Content-Length", 0))
                req = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._send(400, json.dumps({"error": "bad json"}))
            method = req.get("method", "")
            params = req.get("params") or []
            rid = req.get("id", 1)
            if method != "eth_call":
                return self._send(200, json.dumps({
                    "jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32601, "message": "unsupported method"}}))
            call = params[0] if params else {}
            with LOCK:
                r = self.chain.eth_call(str(call.get("to", "")), str(call.get("data", "")))
            if "error" in r and not r.get("ok"):
                out = {"jsonrpc": "2.0", "id": rid,
                       "error": {"code": -32000, "message": str(r["error"])}}
            else:
                out = {"jsonrpc": "2.0", "id": rid, "result": "0x" + r.get("output", "")}
            return self._send(200, json.dumps(out, ensure_ascii=False))
        if self.path != "/rpc":
            return self._send(404, json.dumps({"error": "not found"}))
        try:
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, json.dumps({"error": "bad json"}))
        with LOCK:
            out = self.rpc(req.get("method", ""), req.get("params", {}) or {})
        self._send(200, json.dumps(out, ensure_ascii=False))

    def log_message(self, *a):
        pass

    def rpc(self, m, p):
        c = self.chain
        if m == "status":
            return c.status()
        if m == "blocks":
            limit = int(p.get("limit", 50))
            offset = int(p.get("offset", 0))
            return {"blocks": c.blocks_list(limit, offset), "total": len(c.blocks)}
        if m == "block":
            b = c.find_block(str(p.get("q", "")))
            return b or {"error": "block not found"}
        if m == "tx":
            t = c.find_tx(str(p.get("q", "")))
            return t or {"error": "tx not found"}
        if m == "txs":
            limit = int(p.get("limit", 50))
            offset = int(p.get("offset", 0))
            return {"txs": c.txs_list(limit, offset),
                    "total": sum(len(b["txs"]) for b in c.blocks)}
        if m == "account":
            return c.account(str(p.get("q", "")))
        if m == "did":
            return c.did_document(str(p.get("q", "")))
        if m == "prepare":
            return c.prepare(str(p.get("from", "")), str(p.get("to", "")),
                             p.get("amount", 0))
        if m == "submit":
            return c.submit(p.get("tx") or {}, str(p.get("sig", "")),
                            str(p.get("from_pubkey", "")))
        if m == "mine":
            return c.mine()
        if m == "params":
            return c.params_info()
        if m == "validators":
            return c.validators_info()
        if m == "check_sig":
            return c.check_sig(str(p.get("pubkey", "")), str(p.get("digest", "")),
                               str(p.get("sig", "")), p.get("ctx", "TRC-v1"))
        if m == "contracts":
            return {"contracts": c.contracts_list()}
        if m == "contract":
            return c.contract_info(str(p.get("q", "")))
        return {"error": f"unknown method: {m}"}


def make_server(chain, host="127.0.0.1", port=8790):
    class Bound(Handler):
        pass
    Bound.chain = chain
    return ThreadingHTTPServer((host, port), Bound)


def main():
    ap = argparse.ArgumentParser(description="TRC v4.4 单节点")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--no-auto-mine", action="store_true")
    args = ap.parse_args()

    chain = chain_v4.ChainV4(data_dir=args.data_dir, auto_mine=not args.no_auto_mine)
    srv = make_server(chain, args.host, args.port)
    st = chain.status()
    print("TRC v4.4 devnode")
    print(f"  chain_id : {st['chain_id']}  version {st['version']}")
    print(f"  genesis  : {st['genesis']}")
    print(f"  validator: {st['validator_did']}")
    print(f"  height   : {st['height']}  blocks {st['blocks']}  accounts {st['accounts']}")
    print(f"  data     : {chain.data_dir}")
    print(f"  listen   : http://{args.host}:{args.port}")
    print(f"  did      : http://{args.host}:{args.port}/did/{{did}}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
