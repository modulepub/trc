<script setup lang="ts">
import type { ContractRow } from '@/pages/node/model'
import { rpc } from '@/pages/node/api'
import { addressText, copyText, errorMessage } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '合约',
    backgroundColor: '#0b0e13',
  },
})

const list = ref<ContractRow[]>([])
const errorText = ref('')
const loaded = ref(false)

onMounted(async () => {
  try {
    const res = await rpc<{ contracts?: ContractRow[] }>('contracts')
    list.value = res.contracts || []
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到合约列表')
  }
  finally {
    loaded.value = true
  }
})
</script>

<template>
  <view>
    <view class="nb-title">
      合约
    </view>
    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view v-else-if="loaded && !list.length" class="nb-empty">
      还没有部署合约。部署交易的 to 是 H(from ‖ nonce)，data 是字节码。
    </view>
    <view v-for="item in list" :key="item.address" class="nb-item" @click="copyText(addressText(item.address))">
      <view class="nb-field grow">
        <text class="nb-k">合约地址</text>
        <text class="nb-v nb-link nb-mono">{{ addressText(item.address) }}</text>
      </view>
      <view class="nb-field">
        <text class="nb-k">代码大小</text>
        <text class="nb-v nb-mono">{{ item.code_size }} B</text>
      </view>
      <view class="nb-field">
        <text class="nb-k">存储槽</text>
        <text class="nb-v nb-mono">{{ item.slots }}</text>
      </view>
    </view>
    <view class="nb-sub" style="margin-top: 14px">
      当前是 EVM 子集：可以部署、调用、SSTORE 和 LOG，gas 按执行步数计算。名称索引（0x08）还没有启用。
    </view>
  </view>
</template>
