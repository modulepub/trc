<script setup lang="ts">
import type { BlockDetail } from '@/pages/node/model'
import { rpc } from '@/pages/node/api'
import { openTx } from '@/pages/node/nav'
import { addressText, copyText, errorMessage, formatCount, formatTrc, shortText, txStatus } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '区块详情',
    backgroundColor: '#0b0e13',
  },
})

const errorText = ref('')
const block = ref<BlockDetail | null>(null)

onLoad(async (query) => {
  const q = String(query?.q || '')
  if (!q) {
    errorText.value = '缺少区块高度或哈希'
    return
  }
  try {
    const row = await rpc<BlockDetail>('block', { q })
    if (row.error || !row.header) {
      errorText.value = row.error || '没找到这个区块'
      return
    }
    block.value = row
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到这个区块')
  }
})
</script>

<template>
  <view>
    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <template v-else-if="block && block.header">
      <view class="nb-title">
        区块 #{{ block.header.height }}
      </view>
      <view class="nb-card">
        <view class="nb-kv">
          <view class="nb-kv-row">
            <text class="nb-k">哈希</text>
            <text class="nb-v nb-mono nb-link" @click="copyText(block.hash)">{{ block.hash }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">父哈希</text>
            <text class="nb-v nb-mono">{{ block.header.parent_hash }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">状态根</text>
            <text class="nb-v nb-mono">{{ block.header.state_root }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">交易根</text>
            <text class="nb-v nb-mono">{{ block.header.tx_root }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">gas 使用</text>
            <text class="nb-v nb-mono">{{ formatCount(block.header.gas_used) }} / 30,000,000</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">出块槽位</text>
            <text class="nb-v nb-mono">{{ block.header.proposer_slot }}</text>
          </view>
        </view>
      </view>

      <view class="nb-sec-h">
        <text class="nb-h2">交易（{{ block.txs?.length || 0 }}）</text>
      </view>
      <view v-if="!block.txs?.length" class="nb-empty">
        创世块没有交易
      </view>
      <view v-for="item in block.txs" :key="item.txid" class="nb-item" @click="openTx(item.txid)">
        <view class="nb-field grow">
          <text class="nb-k">哈希</text>
          <text class="nb-v nb-link nb-mono">{{ shortText(item.txid) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">从</text>
          <text class="nb-v nb-mono">{{ shortText(addressText(item.from), 8) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">到</text>
          <text class="nb-v nb-mono">{{ shortText(addressText(item.to), 8) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">金额</text>
          <text class="nb-v nb-mono">{{ formatTrc(item.amount) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">状态</text>
          <text class="nb-pill" :class="txStatus(item.status).tone">{{ txStatus(item.status).text }}</text>
        </view>
      </view>
    </template>
  </view>
</template>
