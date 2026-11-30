<script setup lang="ts">
import type { TxDetail } from '@/pages/node/model'
import { rpc } from '@/pages/node/api'
import { openBlock } from '@/pages/node/nav'
import { addressText, copyText, errorMessage, formatTrc, shortText, txStatus } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '交易详情',
    backgroundColor: '#0b0e13',
  },
})

const errorText = ref('')
const data = ref<TxDetail | null>(null)

onLoad(async (query) => {
  const q = String(query?.q || '')
  if (!q) {
    errorText.value = '缺少交易哈希'
    return
  }
  try {
    const row = await rpc<TxDetail>('tx', { q })
    if (row.error || !row.tx) {
      errorText.value = row.error || '没找到这笔交易'
      return
    }
    data.value = row
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到这笔交易')
  }
})

function endorserText() {
  const tx = data.value?.tx
  if (!tx || tx.guardian_slot === undefined)
    return '无（未背书，不能入块）'
  return `#${tx.guardian_slot} · ${shortText(tx.guardian_sig || '', 14)}`
}
</script>

<template>
  <view>
    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <template v-else-if="data && data.tx">
      <view class="nb-title">
        交易详情
      </view>
      <view class="nb-card">
        <view class="nb-kv">
          <view class="nb-kv-row">
            <text class="nb-k">哈希</text>
            <text class="nb-v nb-mono nb-link" @click="copyText(data.tx.txid)">{{ data.tx.txid }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">状态</text>
            <text class="nb-pill" :class="txStatus(data.tx.status).tone">{{ txStatus(data.tx.status).text }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">从</text>
            <text class="nb-v nb-mono">{{ addressText(data.tx.from) }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">到</text>
            <text class="nb-v nb-mono">{{ addressText(data.tx.to) }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">金额</text>
            <text class="nb-v nb-mono">{{ formatTrc(data.tx.amount) }} TRC</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">nonce</text>
            <text class="nb-v nb-mono">{{ data.tx.nonce }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">gas</text>
            <text class="nb-v nb-mono">{{ data.tx.gas_limit }} × {{ data.tx.gas_price }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">所属块</text>
            <text
              v-if="data.block !== null && data.block !== undefined && data.block !== ''"
              class="nb-v nb-mono nb-link"
              @click="openBlock(data.block)"
            >
              {{ data.block }}
            </text>
            <text v-else class="nb-v">待打包</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">签名</text>
            <text class="nb-v nb-mono">{{ data.tx.sig || '—' }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">背书人</text>
            <text class="nb-v nb-mono">{{ endorserText() }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">背书签名</text>
            <text class="nb-v nb-mono">{{ data.tx.guardian_sig || '—' }}</text>
          </view>
        </view>
      </view>
    </template>
  </view>
</template>
