"""最小 EVM 子集：够跑 Solidity 编译出的简单合约（部署 + 调用）。

只实现确定性状态转换，不碰网络、时间、外部调用；gas 按"每步 1"计，
存储与内存另加固定附加费。完整指令级气表见白皮书 §7.9，这里是 M4 的第一版。
"""
U256 = (1 << 256) - 1


class EVM:
    def __init__(self, code: bytes, calldata: bytes = b"", address: bytes = b"\0" * 20,
                 caller: bytes = b"\0" * 20, value: int = 0, storage=None,
                 chain_id: int = 7001, keccak=None):
        self.code = code
        self.calldata = calldata
        self.address = address
        self.caller = caller
        self.value = value
        self.storage = storage if storage is not None else {}
        self.chain_id = chain_id
        self.keccak = keccak
        self.stack = []
        self.mem = bytearray()
        self.pc = 0
        self.gas = 0
        self.logs = []
        self.return_data = b""

    # --- 基础操作 ---
    def _pop(self):
        if not self.stack:
            raise RuntimeError("stack underflow")
        return self.stack.pop()

    def _push(self, v):
        self.stack.append(v & U256)

    def _mem_expand(self, end):
        if end > len(self.mem):
            words = (end + 31) // 32
            self.mem.extend(b"\0" * (words * 32 - len(self.mem)))
            self.gas += (words - len(self.mem) // 32) * 3

    def _read(self, off, size):
        if size == 0:
            return b""
        self._mem_expand(off + size)
        return bytes(self.mem[off:off + size])

    def _write(self, off, data):
        if not data:
            return
        self._mem_expand(off + len(data))
        self.mem[off:off + len(data)] = data

    def _to_int(self, data):
        return int.from_bytes(data, "big") if data else 0

    def run(self):
        code = self.code
        try:
            while self.pc < len(code):
                op = code[self.pc]
                self.pc += 1
                self.gas += 1
                if 0x60 <= op <= 0x7f:                      # PUSHn
                    n = op - 0x5f
                    self._push(self._to_int(code[self.pc:self.pc + n]))
                    self.pc += n
                    continue
                if 0x80 <= op <= 0x8f:                      # DUPn
                    n = op - 0x7f
                    if len(self.stack) < n:
                        raise RuntimeError("stack underflow")
                    self._push(self.stack[-n])
                    continue
                if 0x90 <= op <= 0x9f:                      # SWAPn
                    n = op - 0x8f
                    if len(self.stack) < n + 1:
                        raise RuntimeError("stack underflow")
                    self.stack[-1], self.stack[-1 - n] = self.stack[-1 - n], self.stack[-1]
                    continue
                if op == 0x5f:                              # PUSH0
                    self._push(0); continue
                if op == 0x00:                              # STOP
                    break
                if op == 0x01:
                    self._push(self._pop() + self._pop())
                elif op == 0x02:
                    self._push(self._pop() * self._pop())
                elif op == 0x03:
                    a, b = self._pop(), self._pop(); self._push(a - b)
                elif op == 0x04:
                    a, b = self._pop(), self._pop(); self._push(0 if b == 0 else a // b)
                elif op == 0x06:
                    a, b = self._pop(), self._pop(); self._push(0 if b == 0 else a % b)
                elif op == 0x10:
                    a, b = self._pop(), self._pop(); self._push(1 if a < b else 0)
                elif op == 0x11:
                    a, b = self._pop(), self._pop(); self._push(1 if a > b else 0)
                elif op == 0x12:
                    a, b = self._pop(), self._pop()
                    sa = a - (1 << 256) if a >> 255 else a
                    sb = b - (1 << 256) if b >> 255 else b
                    self._push(1 if sa < sb else 0)
                elif op == 0x13:
                    a, b = self._pop(), self._pop()
                    sa = a - (1 << 256) if a >> 255 else a
                    sb = b - (1 << 256) if b >> 255 else b
                    self._push(1 if sa > sb else 0)
                elif op == 0x14:
                    self._push(1 if self._pop() == self._pop() else 0)
                elif op == 0x15:
                    self._push(1 if self._pop() == 0 else 0)
                elif op == 0x16:
                    self._push(self._pop() & self._pop())
                elif op == 0x17:
                    self._push(self._pop() | self._pop())
                elif op == 0x18:
                    self._push(self._pop() ^ self._pop())
                elif op == 0x19:
                    self._push(~self._pop())
                elif op == 0x1a:
                    i, v = self._pop(), self._pop()
                    self._push((v >> (248 - 8 * i)) & 0xff if i < 32 else 0)
                elif op == 0x1b:
                    s, v = self._pop(), self._pop(); self._push(v << s if s < 256 else 0)
                elif op == 0x1c:
                    s, v = self._pop(), self._pop(); self._push(v >> s if s < 256 else 0)
                elif op == 0x1d:
                    s, v = self._pop(), self._pop()
                    sv = v - (1 << 256) if v >> 255 else v
                    self._push((sv >> s) if s < 256 else (0 if sv >= 0 else U256))
                elif op == 0x20:                            # SHA3
                    off, size = self._pop(), self._pop()
                    self.gas += 30 + 6 * ((size + 31) // 32)
                    self._push(self._to_int(self.keccak(self._read(off, size))))
                elif op == 0x30:
                    self._push(self._to_int(self.address))
                elif op == 0x31:
                    self._pop(); self._push(0)
                elif op == 0x32:
                    self._push(self._to_int(self.caller))
                elif op == 0x33:
                    self._push(self._to_int(self.caller))
                elif op == 0x34:
                    self._push(self.value)
                elif op == 0x35:
                    off = self._pop()
                    self._push(self._to_int(self.calldata[off:off + 32].ljust(32, b"\0")))
                elif op == 0x36:
                    self._push(len(self.calldata))
                elif op == 0x37:
                    d, s, n = self._pop(), self._pop(), self._pop()
                    self._write(d, self.calldata[s:s + n].ljust(n, b"\0"))
                elif op == 0x38:
                    self._push(len(self.code))
                elif op == 0x39:
                    d, s, n = self._pop(), self._pop(), self._pop()
                    self._write(d, self.code[s:s + n].ljust(n, b"\0"))
                elif op == 0x3a:
                    self._push(0)
                elif op == 0x3d:
                    self._push(len(self.return_data))
                elif op == 0x3e:
                    d, s, n = self._pop(), self._pop(), self._pop()
                    self._write(d, self.return_data[s:s + n].ljust(n, b"\0"))
                elif 0x40 <= op <= 0x48:
                    self._push(self.chain_id if op == 0x46 else 0)
                elif op == 0x50:
                    self._pop()
                elif op == 0x51:
                    off = self._pop(); self._push(self._to_int(self._read(off, 32)))
                elif op == 0x52:
                    off, val = self._pop(), self._pop()
                    self._write(off, val.to_bytes(32, "big"))
                elif op == 0x53:
                    off, val = self._pop(), self._pop()
                    self._write(off, bytes([val & 0xff]))
                elif op == 0x54:
                    self._push(int.from_bytes(self.storage.get(self._pop(), b"\0" * 32), "big"))
                elif op == 0x55:
                    slot, val = self._pop(), self._pop()
                    self.gas += 100
                    self.storage[slot] = val.to_bytes(32, "big")
                elif op == 0x56:
                    dest = self._pop()
                    if dest >= len(self.code) or self.code[dest] != 0x5b:
                        raise RuntimeError("bad jump")
                    self.pc = dest
                elif op == 0x57:
                    dest, cond = self._pop(), self._pop()
                    if cond:
                        if dest >= len(self.code) or self.code[dest] != 0x5b:
                            raise RuntimeError("bad jump")
                        self.pc = dest
                elif op == 0x58:
                    self._push(self.pc - 1)
                elif op == 0x59:
                    self._push(len(self.mem))
                elif op == 0x5a:
                    self._push(10 ** 9)
                elif op == 0x5b:
                    pass
                elif 0xa0 <= op <= 0xa4:
                    off, size = self._pop(), self._pop()
                    topics = [self._pop() for _ in range(op - 0xa0)]
                    self.logs.append({"data": self._read(off, size), "topics": topics})
                elif op == 0xf3:                            # RETURN
                    off, size = self._pop(), self._pop()
                    self.return_data = self._read(off, size)
                    return self._done(True)
                elif op == 0xfd:                            # REVERT
                    off, size = self._pop(), self._pop()
                    self.return_data = self._read(off, size)
                    return self._done(False)
                elif op == 0xfe:
                    raise RuntimeError("invalid opcode")
                else:
                    raise RuntimeError("unsupported opcode 0x%02x" % op)
            return self._done(True)
        except Exception as e:
            return {"ok": False, "output": b"", "gas_used": self.gas + 1,
                    "logs": self.logs, "error": str(e)}

    def _done(self, ok):
        return {"ok": ok, "output": self.return_data, "gas_used": self.gas,
                "logs": self.logs, "error": "" if ok else "revert"}
