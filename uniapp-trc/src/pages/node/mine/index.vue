<script setup lang="ts">
import type { AccountInfo } from '@/pages/node/model'
import NodeEndpoint from '@/pages/node/components/NodeEndpoint.vue'
import { rpc } from '@/pages/node/api'
import { openAccount } from '@/pages/node/nav'
import { addressText, copyText, errorMessage, formatTrc } from '@/pages/node/text'
import { connectWallet, disconnectWallet, wallet, walletOnThisDevice } from '@/pages/node/wallet'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '我的',
    backgroundColor: '#0b0e13',
  },
})

const account = ref<AccountInfo | null>(null)
const errorText = ref('')

const onTrc = computed(() => String(wallet.chainId).toLowerCase() === '0x1b59')

async function load() {
  if (!wallet.address) {
    account.value = null
    errorText.value = ''
    return
  }
  try {
    const row = await rpc<AccountInfo>('account', { q: wallet.address })
    account.value = row.error ? null : row
    errorText.value = row.error || ''
  }
  catch (error) {
    account.value = null
    errorText.value = errorMessage(error, '读不到这个地址')
  }
}

watch(() => wallet.address, () => {
  void load()
}, { immediate: true })
</script>

<template>
  <view>
    <view class="nb-title">
      我的
    </view>
    <view class="nb-sub">
      钱包和节点地址放在这里。链上页面不保存私钥。
    </view>

    <view class="nb-card">
      <view class="nb-stat-k">
        当前节点
      </view>
      <NodeEndpoint @changed="load" />
    </view>

    <view v-if="!walletOnThisDevice" class="nb-warn" style="margin-top: 12px">
      这个端不能调用浏览器钱包。区块、交易和账户仍然可以看；转账和节点签名请用浏览器打开。
    </view>

    <view class="nb-card">
      <view class="nb-stat-k">
        钱包
      </view>
      <view class="nb-stat-v nb-mono" style="font-size: 14px">
        {{ wallet.address ? addressText(wallet.address) : '未连接' }}
      </view>
      <view class="nb-stat-s">
        <template v-if="wallet.address">
          MetaMask · 链 {{ wallet.chainId || '未知' }}{{ onTrc ? '（TRC）' : '（还没切到 TRC）' }}
        </template>
        <template v-else>
          只支持 MetaMask。TronLink 连的是 TRON，不能用在这条链上。
        </template>
      </view>
      <view class="nb-node-actions">
        <view v-if="!wallet.address" class="nb-btn" @click="connectWallet">
          连接钱包
        </view>
        <template v-else>
          <view class="nb-btn ghost" @click="copyText(addressText(wallet.address))">
            复制地址
          </view>
          <view class="nb-btn ghost" @click="disconnectWallet">
            断开
          </view>
          <view class="nb-btn" @click="openAccount(wallet.address)">
            查看账户
          </view>
        </template>
      </view>
    </view>

    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view v-if="wallet.address && account" class="nb-stats">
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
          {{ account.nonce ?? '—' }}
        </view>
        <view class="nb-stat-s">
          已发出的交易数
        </view>
      </view>
    </view>
  </view>
</template>
