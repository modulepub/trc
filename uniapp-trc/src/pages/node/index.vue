<script setup lang="ts">
import type { BlockSummary, ChainStatus, TxSummary } from '@/pages/node/model'
import { nodeBase, rpc } from '@/pages/node/api'
import { openBlock, openMenu, openTx } from '@/pages/node/nav'
import { usePoll } from '@/pages/node/poll'
import { addressText, copyText, errorMessage, formatCount, formatTrc, shortText, txStatus } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '概览',
    backgroundColor: '#0b0e13',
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
  <view>
    <view class="nb-title">
      概览
    </view>
    <view class="nb-sub">
      节点 {{ nodeBase }}
    </view>
    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view v-if="loading && !status" class="nb-empty">
      正在读取节点…
    </view>

    <template v-if="status">
      <view class="nb-stats">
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
            内存池
          </view>
          <view class="nb-stat-v">
            {{ status.mempool }}
          </view>
          <view class="nb-stat-s">
            待打包交易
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
