/** 节点 /rpc 里页面会读到的字段 */

export interface ChainStatus {
  height: number | string
  blocks: number | string
  accounts: number | string
  mempool: number | string
  coefficient: number | string
  version?: number | string
  dids?: number | string
  contracts?: number | string
  address?: string
  can_endorse?: boolean
  endorse_reason?: string
  capacity?: string | number
  node_status?: string
  produced?: number | string
  recent_txs?: number | string
  endorsed_volume?: string | number
  pubkey?: string
  stake?: string | number
  genesis?: string
  state_root?: string
}

export interface BlockSummary {
  hash: string
  height: number | string
  txs: number | string
  gas_used: number | string
  state_root?: string
  parent?: string
}

export interface TxSummary {
  txid: string
  from: string
  to: string
  amount: string | number
  status?: string
  height?: number | string
  fee?: string | number
}

export interface AccountInfo {
  error?: string
  balance?: string | number
  nonce?: number | string
  history?: TxSummary[]
}

export interface BlockDetail {
  error?: string
  hash?: string
  header?: {
    height: number | string
    parent_hash: string
    state_root: string
    tx_root: string
    gas_used: number | string
    proposer_slot: number | string
  }
  txs?: TxSummary[]
}

export interface TxDetail {
  error?: string
  block?: number | string | null
  tx?: {
    txid: string
    status?: string
    from: string
    to: string
    amount: string | number
    nonce: number | string
    gas_limit: string | number
    gas_price: string | number
    sig?: string
    guardian_slot?: number
    guardian_sig?: string
  }
}

export interface ContractRow {
  did: string
  name?: string
  root_name?: string
  verified?: boolean
  verified_by?: string
  source?: string
  artifact?: string
  deployer?: string
  created?: number | string
  code_size?: number | string
  code_hash?: string
  balance?: string | number
  /** v1 节点兼容字段 */
  address?: string
  slots?: number | string
}

export interface ContractDetail extends ContractRow {
  error?: string
  id32?: string
  code?: string
  nonce?: number | string
  storage?: Record<string, string>
}

export interface SignPrep {
  error?: string
  sign_message?: string
  from?: string
  to?: string
  amount?: string
  nonce?: number | string
  gas_limit?: number | string
  gas_price?: number | string
}

export interface SubmitResult {
  error?: string
  txid?: string
  ok?: boolean
}

export interface StakeResult {
  error?: string
  stake?: string | number
  delta?: number | string
}

export interface NodeHealth {
  chain_id?: number | string
  ok?: boolean
}
