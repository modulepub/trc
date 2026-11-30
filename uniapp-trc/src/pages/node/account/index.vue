<script setup lang="ts">
import type { AccountInfo } from '@/pages/node/model'
import { rpc } from '@/pages/node/api'
import { addressBare, addressText, copyText, errorMessage, formatTrc, shortText, txStatus } from '@/pages/node/text'
import { wallet } from '@/pages/node/wallet'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '账户',
    backgroundColor: '#0b0e13',
  },
})

const addr = ref('')
const account = ref<AccountInfo | null>(null)
const errorText = ref('')
const asked = ref(false)

onLoad((query) => {
  const q = String(query?.q || '')
  if (!q)
    return
  addr.value = q
  void load()
})

watch(() => wallet.address, (value) => {
  if (value && !addr.value) {
    addr.value = value
    void load()
  }
}, { immediate: true })

async function load() {
  const q = addressBare(addr.value)
  if (!q) {
    account.value = null
    errorText.value = ''
    asked.value = false
    return
  }
  try {
    const row = await rpc<AccountInfo>('account', { q })
    asked.value = true
    if (row.error) {
      errorText.value = row.error
      account.value = null
      return
    }
    errorText.value = ''
    account.value = row
  }
  catch (error) {
    asked.value = true
    account.value = null
    errorText.value = errorMessage(error, '查询失败')
  }
}

function useMine() {
  if (!wallet.address) {
    uni.showToast({ title: '还没有连接钱包', icon: 'none' })
    return
  }
  addr.value = wallet.address
  void load()
}

function direction(from: string, to: string) {
  if (addressBare(from) === addressBare(addr.value))
    return `转出 → ${shortText(addressText(to), 8)}`
  return `转入 ← ${shortText(addressText(from), 8)}`
}
</script>

<template>
  <view>
    <view class="nb-title">
      账户
    </view>
    <view class="nb-search">
      <view class="nb-input-wrap">
        <input
          v-model="addr"
          class="nb-input"
          placeholder="输入地址，查询余额、nonce 和交易记录"
          placeholder-class="nb-ph"
          confirm-type="search"
          @confirm="load"
        >
      </view>
      <view class="nb-btn" @click="load">
        查询
      </view>
      <view v-if="wallet.address" class="nb-btn ghost" @click="useMine">
        我的地址
      </view>
    </view>

    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view v-else-if="!asked" class="nb-empty">
      输入地址后查询
    </view>
    <template v-else-if="account">
      <view class="nb-stats">
        <view class="nb-stat">
          <view class="nb-stat-k">
            余额
          </view>
          <view class="nb-stat-v">
            {{ formatTrc(account.balance) }}
          </view>
          <view class="nb-stat-s">
            TRC
          </view>
        </view>
        <view class="nb-stat">
          <view class="nb-stat-k">
            nonce
          </view>
          <view class="nb-stat-v">
            {{ account.nonce }}
          </view>
          <view class="nb-stat-s">
            已发出的交易数
          </view>
        </view>
      </view>
      <view class="nb-sec-h">
        <text class="nb-h2">交易记录</text>
      </view>
      <view v-if="!account.history?.length" class="nb-empty">
        暂无记录
      </view>
      <view v-for="item in account.history" :key="item.txid" class="nb-item">
        <view class="nb-field grow">
          <text class="nb-k">哈希</text>
          <text class="nb-v nb-link nb-mono" @click="copyText(item.txid)">{{ shortText(item.txid) }}</text>
        </view>
        <view class="nb-field grow">
          <text class="nb-k">方向</text>
          <text class="nb-v">{{ direction(item.from, item.to) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">金额</text>
          <text class="nb-v nb-mono">{{ formatTrc(item.amount) }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">状态</text>
          <text class="nb-pill" :class="txStatus(item.status).tone">{{ txStatus(item.status).text }}</text>
        </view>
        <view class="nb-field">
          <text class="nb-k">块</text>
          <text class="nb-v nb-mono">{{ item.height ?? '待打包' }}</text>
        </view>
      </view>
    </template>
  </view>
</template>
