<script setup lang="ts">
import type { TxSummary } from '@/pages/node/model'
import { rpc } from '@/pages/node/api'
import { openBlock, openTx } from '@/pages/node/nav'
import { addressText, copyText, errorMessage, formatTrc, shortText, txStatus } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '交易',
    backgroundColor: '#0b0e13',
  },
})

const keyword = ref('')
const txs = ref<TxSummary[]>([])
const errorText = ref('')

async function load() {
  try {
    const res = await rpc<{ txs?: TxSummary[] }>('txs')
    txs.value = res.txs || []
    errorText.value = ''
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到交易列表')
  }
}

function search() {
  const value = keyword.value.trim()
  if (!/^[0-9a-f]{64}$/i.test(value)) {
    uni.showToast({ title: '交易哈希是 64 位十六进制', icon: 'none' })
    return
  }
  openTx(value)
}

onMounted(load)
</script>

<template>
  <view>
    <view class="nb-title">
      交易
    </view>
    <view class="nb-search">
      <view class="nb-input-wrap">
        <input
          v-model="keyword"
          class="nb-input"
          placeholder="交易哈希（64 位十六进制）"
          placeholder-class="nb-ph"
          confirm-type="search"
          @confirm="search"
        >
      </view>
      <view class="nb-btn" @click="search">
        查询
      </view>
    </view>
    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view v-if="!txs.length && !errorText" class="nb-empty">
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
        <text class="nb-v nb-link nb-mono" @click.stop="item.height !== undefined && item.height !== '' && openBlock(item.height)">{{ item.height }}</text>
      </view>
    </view>
  </view>
</template>
