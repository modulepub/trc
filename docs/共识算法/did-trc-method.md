# did:trc 方法规范（草案 0.1）

> 配套 [TRC-v4.4.md](TRC-v4.4.md)。本文件定义 `did:trc` 的 DID 语法、文档、解析与安全边界；TRC 规范以 v4.4 为准，本文件不重复账本规则。

**状态** 草案 0.1（2026-12-07）　**适用** TRC v4.4（ML-DSA-65 + DID）
**依赖** W3C DID Core 1.0、DID Resolution 1.0、NIST FIPS 204（ML-DSA-65）

## 1 方法名与语法

    did       = "did:trc:" method-specific-id
    method-specific-id = multibase-base58btc( 0x12 0x20 || id32 )
    id32      = SHA-256( "TRC:DID:" || publicKey )

- `0x12 0x20`：multihash 的 sha2-256 前缀（`0x12` = sha2-256，`0x20` = 32 字节）；
- `multibase-base58btc`：前缀 `z`，后接 base58btc 编码；
- `publicKey`：ML-DSA-65 公钥，1952 字节；
- DID 长度固定约 55 字符；`id32` 是 32 字节账户键，DID 是它的外部表示。

**示例：**

    did:trc:zQmQH8SX2okEBGqVANPrLihEGD9FWrBzzEqv3Q7daRdyVyg
    did:trc:zQmUiNo62q6WwfsCNYJgr3pM89h8KyXMDFfBVwajoFbqnJv

保留 DID：`did:trc:system`，只用于系统交易，不对应任何公钥。

## 2 DID 文档

```json
{
  "@context": ["https://www.w3.org/ns/did/v1"],
  "id": "did:trc:zQmQH8SX2okEBGqVANPrLihEGD9FWrBzzEqv3Q7daRdyVyg",
  "verificationMethod": [{
    "id": "did:trc:zQmQH8SX2okEBGqVANPrLihEGD9FWrBzzEqv3Q7daRdyVyg#ml-dsa-65",
    "type": "JsonWebKey2020",
    "controller": "did:trc:zQmQH8SX2okEBGqVANPrLihEGD9FWrBzzEqv3Q7daRdyVyg",
    "publicKeyJwk": {
      "kty": "AKP",
      "alg": "ML-DSA-65",
      "pub": "<base64url(1952 B)>"
    }
  }],
  "authentication": ["did:trc:zQmQH8SX2okEBGqVANPrLihEGD9FWrBzzEqv3Q7daRdyVyg#ml-dsa-65"],
  "assertionMethod": ["did:trc:zQmQH8SX2okEBGqVANPrLihEGD9FWrBzzEqv3Q7daRdyVyg#ml-dsa-65"]
}
```

- `kty:"AKP"`、`alg:"ML-DSA-65"` 取自 IETF 后量子 JOSE 草案；草案定稿前以本方法规范为准；
- 验证方法 `type` 固定 `JsonWebKey2020`，`id` 片段固定 `#ml-dsa-65`；
- 文档由链上 0x09 叶（`id32` → 公钥）生成，不单独存 JSON。

## 3 解析

**入口：** `GET /did/{did}`

**成功（200，`application/did+ld+json`）：**

```json
{
  "didDocument": { "...": "见 §2" },
  "didResolutionMetadata": { "contentType": "application/did+ld+json" },
  "didDocumentMetadata": {
    "created": "2026-12-07T00:00:00Z",
    "updated": "2026-12-07T00:00:00Z",
    "versionId": "1",
    "deactivated": false,
    "trc:height": 12345
  }
}
```

**未上链公钥（200 + `didDocument: null`）：**

```json
{
  "didDocument": null,
  "didResolutionMetadata": { "error": "notFound" },
  "didDocumentMetadata": {}
}
```

**非法 DID（400）：**

```json
{
  "didDocument": null,
  "didResolutionMetadata": { "error": "invalidDid" },
  "didDocumentMetadata": {}
}
```

- 解析只读链上状态，不依赖索引器；索引器只能给定位，最终以全节点 0x09 叶为准；
- 公钥在首次交易时写入 0x09 叶（见 TRC v4.4 §3.9）；写入前解析为 `notFound`；
- `trc:height` 是首次写入公钥的高度。

## 4 创建、更新、停用

| 操作 | 规则 |
|---|---|
| 创建 | 首次交易带 `from_pubkey`，链校验 `SHA-256("TRC:DID:"‖pubkey) == id32` 后写 0x09；DID 同时生效 |
| 读取 | `GET /did/{did}`，或按 `id32` 读 0x09 叶 |
| 更新 | **本版不支持**同一 DID 换钥；换钥 = 新 DID（新公钥 → 新 id32） |
| 停用 | **本版不提供** DID 停用；账户余额可为 0，DID 仍可解析 |

> 将来若要支持"同一身份换钥"，用 DID 文档的 `controller` + `verificationMethod` 更新；
> 链上需新增 controller 叶与轮换交易，属于硬分叉，不在 0.1。

## 5 安全与隐私

- **哈希绑定**：DID 只承诺公钥哈希；不知道公钥无法伪造签名；
- **公钥披露**：首次使用后公钥上链，公开可查；这是可验证性的代价，不是隐私泄漏；
- **抗量子**：ML-DSA-65（FIPS 204）为 NIST category 3；哈希 SHA-256 在 Grover 下仍有约 128 位原像安全；
- **无 PII**：DID 不含姓名、邮箱、设备号；业务方不要把 PII 写进 DID 或 DID 文档；
- **解析信任**：解析结果来自链上状态；客户端应校验返回公钥的哈希与 DID 一致；
- **拒绝服务**：解析接口限流；`did:trc:...` 长度固定，便于校验，不接受任意长字符串。

## 6 与 TRC 账本的关系

- 账户键：`id32`（TRC v4.4 §3.7.1 的 0x01/0x09 叶）；
- 交易：`from_did` / `to_did` 是 DID 字符串；`TxEnvelope.from_pubkey` 只在首用携带；
- 签名：ML-DSA-65，签名域见 TRC v4.4 §3.9；上下文串 `TRC-v1`；
- EVM：20 字节地址只是 `evm_alias`，不是 DID；`ecrecover` 禁用。

## 7 一致性要求

实现本方法规范必须满足：

1. DID 语法与 `id32` 派生逐字节一致；
2. DID 文档字段、`#ml-dsa-65` 片段、JWK 编码一致；
3. 解析结果只来自链上 0x09 叶，不信任索引器；
4. 签名验证使用 FIPS 204 ML-DSA-65，上下文串 `TRC-v1`；
5. 错误码至少覆盖 `invalidDid`、`notFound`。

## 8 参考

- W3C DID Core 1.0：https://www.w3.org/TR/did-core/
- W3C DID Resolution 1.0：https://www.w3.org/TR/did-resolution/
- NIST FIPS 204（ML-DSA）：https://csrc.nist.gov/pubs/fips/204/final
- IETF 后量子 JOSE（AKP）：draft-ietf-jose-pq
