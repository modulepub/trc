<script setup lang="ts">
import type { BlockDetail, BlockSummary } from '@/pages/node/model'
import { rpc } from '@/pages/node/api'
import { openBlock } from '@/pages/node/nav'
import { copyText, errorMessage, formatCount, shortText } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '区块',
    backgroundColor: '#0b0e13',
  },
})

const keyword = ref('')
const blocks = ref<BlockSummary[]>([])
const errorText = ref('')

async function load() {
  try {
    const res = await rpc<{ blocks?: BlockSummary[] }>('blocks')
    blocks.value = res.blocks || []
    errorText.value = ''
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到区块列表')
  }
}

async function search() {
  const value = keyword.value.trim()
  if (!value)
    return
  if (/^\d+$/.test(value)) {
    openBlock(value)
    return
  }
  try {
    const block = await rpc<BlockDetail>('block', { q: value })
    if (block.error || block.header?.height === undefined) {
      uni.showToast({ title: '没找到这个区块', icon: 'none' })
      return
    }
    openBlock(block.header.height)
  }
  catch (error) {
    uni.showToast({ title: errorMessage(error, '查询失败'), icon: 'none' })
  }
}

onMounted(load)
</script>

<template>
  <view>
    <view class="nb-title">
      区块
    </view>
    <view class="nb-search">
      <view class="nb-input-wrap">
        <input
          v-model="keyword"
          class="nb-input"
          placeholder="高度或区块哈希"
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
    <view v-if="!blocks.length && !errorText" class="nb-empty">
      还没有区块
    </view>
    <view v-for="block in blocks" :key="block.hash" class="nb-item" @click="openBlock(block.height)">
      <view class="nb-field">
        <text class="nb-k">高度</text>
        <text class="nb-v nb-link nb-mono">{{ block.height }}</text>
      </view>
      <view class="nb-field grow">
        <text class="nb-k">哈希</text>
        <text class="nb-v nb-mono">{{ shortText(block.hash) }}</text>
      </view>
      <view class="nb-field grow">
        <text class="nb-k">父哈希</text>
        <text class="nb-v nb-mono" @click.stop="copyText(block.parent)">{{ shortText(block.parent) }}</text>
      </view>
      <view class="nb-field">
        <text class="nb-k">交易</text>
        <text class="nb-v">{{ block.txs }}</text>
      </view>
      <view class="nb-field">
        <text class="nb-k">gas</text>
        <text class="nb-v nb-mono">{{ formatCount(block.gas_used) }}</text>
      </view>
    </view>
  </view>
</template>
