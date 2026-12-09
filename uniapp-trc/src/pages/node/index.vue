<script setup lang="ts">
import type { BlockSummary, ChainStatus, TxSummary } from '@/pages/node/model'
import GuardianHero from '@/pages/node/components/GuardianHero.vue'
import { nodeBase, rpc } from '@/pages/node/api'
import { DOCS_WHITEPAPER, openBlock, openExternal, openMenu, openTx } from '@/pages/node/nav'
import { usePoll } from '@/pages/node/poll'
import { addressText, copyText, errorMessage, formatCount, formatTrc, shortText, txStatus } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '首页',
    backgroundColor: '#05080f',
  },
})

const status = ref<ChainStatus | null>(null)
const blocks = ref<BlockSummary[]>([])
const txs = ref<TxSummary[]>([])
const errorText = ref('')
const loading = ref(true)
const leave = ref(false)

onLoad((query) => {
  const kind = String(query?.kind || '')
  const q = String(query?.q || '')
  if (!q)
    return
  if (kind === 'tx' || kind === 'block') {
    leave.value = true
    const page = kind === 'tx' ? 'tx' : 'block'
    uni.redirectTo({ url: `/pages/node/${page}/index?q=${encodeURIComponent(q)}` })
  }
})

async function load() {
  if (leave.value)
    return
  try {
    const [chain, blockRes, txRes] = await Promise.all([
      rpc<ChainStatus>('status'),
      rpc<{ blocks?: BlockSummary[] }>('blocks'),
      rpc<{ txs?: TxSummary[] }>('txs'),
    ])
    status.value = chain
    blocks.value = blockRes.blocks?.slice(0, 5) || []
    txs.value = txRes.txs?.slice(0, 5) || []
    errorText.value = ''
  }
  catch (error) {
    errorText.value = errorMessage(error, '连不上节点')
  }
  finally {
    loading.value = false
  }
}

usePoll(load, 3000, () => !leave.value)

function feeHint() {
  const coefficient = Number(status.value?.coefficient)
  if (!Number.isFinite(coefficient))
    return '—'
  return `${(coefficient / 1e14).toFixed(1)}×10^14`
}


</script>

<template>
  <view class="home-page">
    <view class="home-hero">
      <GuardianHero />
      <view class="home-hero-copy">
        <view class="home-eyebrow">
          <text class="home-pulse" />
          TIME-RIVER CONSENSUS / SENTINEL V4.4
        </view>
        <view class="home-title">
          时间长河
          <text class="home-title-grad">自有守护</text>
        </view>
        <view class="home-lead">
          TRC 以 <text class="home-strong">ML-DSA-65 后量子签名</text> 与
          <text class="home-strong">did:trc</text> 身份，把每一笔交易锚定进不可回滚的时间。
          交易根、状态根、身份表根逐块提交，守护由密码学与可复算的状态完成，而不是信任。
        </view>
        <view class="home-chips">
          <text class="home-chip">ML-DSA-65</text>
          <text class="home-chip">NIST FIPS 204</text>
          <text class="home-chip">DID:TRC</text>
          <text class="home-chip">WEB3 NATIVE</text>
        </view>
        <view class="home-actions">
          <view class="home-btn primary" @click="openMenu('/pages/node/blocks/index')">
            浏览时间账本 <text class="home-arrow">↗</text>
          </view>
          <view class="home-btn ghost" @click="openExternal(DOCS_WHITEPAPER)">
            白皮书 <text class="home-arrow">↗</text>
          </view>
        </view>
      </view>

      <view class="home-hud">
        <view class="home-hud-head">
          <text>SENTINEL / 01</text>
          <text class="home-hud-live">GUARDING</text>
        </view>
        <view class="home-hud-name">
          时间长河守护者
        </view>
        <view class="home-hud-desc">
          POST-QUANTUM ANCHOR · DID NATIVE
        </view>
        <view class="home-hud-grid">
          <view class="home-hud-stat">
            <text>CHAIN HEIGHT</text>
            <text class="home-hud-value">{{ status?.height ?? '—' }}</text>
          </view>
          <view class="home-hud-stat">
            <text>DID ACCOUNTS</text>
            <text class="home-hud-value">{{ status?.dids ?? status?.accounts ?? '—' }}</text>
          </view>
          <view class="home-hud-stat">
            <text>CONTRACTS</text>
            <text class="home-hud-value">{{ status?.contracts ?? '—' }}</text>
          </view>
          <view class="home-hud-stat">
            <text>CONSENSUS</text>
            <text class="home-hud-value">v{{ status?.version ?? 2 }}</text>
          </view>
        </view>
        <view class="home-hud-line">
          <text>STATE ROOT</text>
          <text class="home-hud-root">{{ shortText(status?.state_root || '', 16) || '—' }}</text>
        </view>
        <view class="home-hud-meter">
          <view />
        </view>
      </view>

      <view class="home-hero-foot">
        <text>不可回滚的时间</text>
        <text>ML-DSA-65 · 1952 B PUBLIC KEY</text>
        <text>THREE.JS SENTINEL</text>
      </view>
    </view>

    <view class="home-node-line">
      <text class="home-node-dot" />
      <text class="nb-sub">连接节点</text>
      <text class="nb-mono nb-muted">{{ nodeBase }}</text>
      <text class="home-node-live">实时 · 3s</text>
    </view>

    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view v-if="loading && !status" class="nb-empty">
      正在读取节点…
    </view>

    <template v-if="status">
      <view class="home-feature-grid">
        <view class="home-feature">
          <view class="home-feature-top">
            <text>01</text><text>POST-QUANTUM</text>
          </view>
          <view class="home-feature-title">
            后量子签名
          </view>
          <view class="home-feature-body">
            交易与守护者背书均由 ML-DSA-65 签名，遵循 NIST FIPS 204；公钥 1,952 B，签名 3,309 B。
          </view>
          <view class="home-feature-foot">
            ML-DSA-65 · FIPS 204
          </view>
        </view>
        <view class="home-feature">
          <view class="home-feature-top">
            <text>02</text><text>DID IDENTITY</text>
          </view>
          <view class="home-feature-title">
            DID 身份
          </view>
          <view class="home-feature-body">
            账户以 did:trc 标识，id32 = SHA-256("TRC:DID:" ‖ pubkey)；首笔交易把公钥写入 0x09 叶。
          </view>
          <view class="home-feature-foot">
            did:trc · DID METHOD
          </view>
        </view>
        <view class="home-feature">
          <view class="home-feature-top">
            <text>03</text><text>STATE COMMITMENT</text>
          </view>
          <view class="home-feature-title">
            时间不可回滚
          </view>
          <view class="home-feature-body">
            每个区块提交交易根、状态根与身份表根；状态可从叶到根逐项复算，不依赖任何信任假设。
          </view>
          <view class="home-feature-foot">
            TX_ROOT · STATE_ROOT · REGISTRY_ROOT
          </view>
        </view>
        <view class="home-feature">
          <view class="home-feature-top">
            <text>04</text><text>WEB3 NATIVE</text>
          </view>
          <view class="home-feature-title">
            Web3 原生
          </view>
          <view class="home-feature-body">
            JSON RPC 读写、DID Resolution 返回 application/did+ld+json，EVM 合约以 PQVERIFY 验签。
          </view>
          <view class="home-feature-foot">
            JSON RPC · DID RESOLUTION
          </view>
        </view>
      </view>

      <view class="home-section-head">
        <view>
          <view class="nb-kicker">
            LIVE TELEMETRY
          </view>
          <view class="home-section-title">
            实时概览
          </view>
        </view>
        <text class="nb-chip">
          STATE ROOT {{ shortText(status.state_root || '', 18) }}
        </text>
      </view>

      <view class="nb-stats home-stats">
        <view class="nb-stat">
          <view class="nb-stat-k">
            当前高度
          </view>
          <view class="nb-stat-v">
            {{ status.height }}
          </view>
          <view class="nb-stat-s">
            区块 {{ status.blocks }} 个
          </view>
        </view>
        <view class="nb-stat">
          <view class="nb-stat-k">
            账户数
          </view>
          <view class="nb-stat-v">
            {{ status.accounts }}
          </view>
          <view class="nb-stat-s">
            状态叶 {{ status.accounts }} 个
          </view>
        </view>
        <view class="nb-stat">
          <view class="nb-stat-k">
            合约数
          </view>
          <view class="nb-stat-v">
            {{ status.contracts ?? 0 }}
          </view>
          <view class="nb-stat-s">
            已部署代码
          </view>
        </view>
        <view class="nb-stat">
          <view class="nb-stat-k">
            手续费系数
          </view>
          <view class="nb-stat-v">
            {{ feeHint() }}
          </view>
          <view class="nb-stat-s">
            一次转账约 1 TRC
          </view>
        </view>
      </view>

      <view class="nb-sec-h">
        <text class="nb-h2">最新区块</text>
        <text class="nb-link" @click="openMenu('/pages/node/blocks/index')">全部</text>
      </view>
      <view v-if="!blocks.length" class="nb-empty">
        还没有区块
      </view>
      <view v-for="block in blocks" :key="block.hash" class="nb-item" @click="openBlock(block.height)">
        <view class="nb-field">
          <text class="nb-k">高度</text>
          <text class="nb-v nb-link nb-mono">{{ block.height }}</text>
        </view>
        <view class="nb-field grow">
          <text class="nb-k">哈希</text>
          <text class="nb-v nb-mono" @click.stop="copyText(block.hash)">{{ shortText(block.hash) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">交易</text>
          <text class="nb-v">{{ block.txs }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">gas</text>
          <text class="nb-v nb-mono">{{ formatCount(block.gas_used) }}</text>
        </view>
        <view class="nb-field grow">
          <text class="nb-k">状态根</text>
          <text class="nb-v nb-mono" @click.stop="copyText(block.state_root)">{{ shortText(block.state_root) }}</text>
        </view>
      </view>

      <view class="nb-sec-h">
        <text class="nb-h2">最近交易</text>
        <text class="nb-link" @click="openMenu('/pages/node/txs/index')">全部</text>
      </view>
      <view v-if="!txs.length" class="nb-empty">
        还没有交易
      </view>
      <view v-for="item in txs" :key="item.txid" class="nb-item" @click="openTx(item.txid)">
        <view class="nb-field grow">
          <text class="nb-k">交易哈希</text>
          <text class="nb-v nb-link nb-mono">{{ shortText(item.txid) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">从</text>
          <text class="nb-v nb-mono" @click.stop="copyText(addressText(item.from))">{{ shortText(addressText(item.from), 8) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">到</text>
          <text class="nb-v nb-mono" @click.stop="copyText(addressText(item.to))">{{ shortText(addressText(item.to), 8) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">金额</text>
          <text class="nb-v nb-mono">{{ formatTrc(item.amount) }} TRC</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">状态</text>
          <text class="nb-pill" :class="txStatus(item.status).tone">{{ txStatus(item.status).text }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">块</text>
          <text class="nb-v nb-link nb-mono" @click.stop="openBlock(item.height ?? '')">{{ item.height }}</text>
        </view>
      </view>
    </template>
  </view>
</template>
