<script setup lang="ts">
import type { AccountInfo, ChainStatus, SignPrep, StakeResult, SubmitResult } from '@/pages/node/model'
import { rpc } from '@/pages/node/api'
import { addressBare, addressText, errorMessage, formatTrc, nodeStatusText, parseTrc, shortText, unitsToInput } from '@/pages/node/text'
import { wallet, walletSign } from '@/pages/node/wallet'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '节点',
    backgroundColor: '#0b0e13',
  },
})

const status = ref<ChainStatus | null>(null)
const balance = ref<AccountInfo | null>(null)
const errorText = ref('')
const note = ref('')
const modalOpen = ref(false)
const modalMode = ref<'stake' | 'exit' | null>(null)
const stakeInput = ref('')

const isMine = computed(() =>
  !!wallet.address && !!status.value && addressBare(wallet.address) === addressBare(status.value.address),
)

async function load() {
  try {
    status.value = await rpc<ChainStatus>('status')
    errorText.value = ''
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到节点状态')
  }
}

onMounted(load)

function closeModal() {
  modalOpen.value = false
  modalMode.value = null
}

function requireWallet() {
  if (wallet.address)
    return true
  uni.showToast({ title: '先连接守护者钱包', icon: 'none' })
  return false
}

async function signAndSend(kind: 'join' | 'stake' | 'exit', amount?: string) {
  const prep = await rpc<SignPrep>('prepare_sign', {
    kind,
    addr: wallet.address,
    ...(amount ? { amount } : {}),
  })
  if (prep.error)
    throw new Error(prep.error)
  const sig = await walletSign(prep.sign_message || '')
  return sig
}

async function join() {
  if (!requireWallet())
    return
  note.value = ''
  try {
    const sig = await signAndSend('join')
    const result = await rpc<SubmitResult>('join', { addr: wallet.address, sig })
    if (result.error)
      throw new Error(String(result.error))
    note.value = '已加入，节点恢复出块'
    await load()
  }
  catch (error) {
    note.value = errorMessage(error, '加入失败')
  }
}

async function openStake() {
  if (!requireWallet())
    return
  try {
    const chain = await rpc<ChainStatus>('status')
    status.value = chain
    balance.value = await rpc<AccountInfo>('account', { q: wallet.address })
    stakeInput.value = unitsToInput(chain.stake)
    modalMode.value = 'stake'
    modalOpen.value = true
  }
  catch (error) {
    note.value = errorMessage(error, '读不到质押信息')
  }
}

function openExit() {
  if (!requireWallet())
    return
  modalMode.value = 'exit'
  modalOpen.value = true
}

async function confirmModal() {
  if (!wallet.address || !modalMode.value)
    return closeModal()
  try {
    if (modalMode.value === 'stake') {
      const amount = parseTrc(stakeInput.value)
      if (!amount || amount === '0') {
        uni.showToast({ title: '金额不正确', icon: 'none' })
        return
      }
      const sig = await signAndSend('stake', amount)
      const result = await rpc<StakeResult>('stake', { addr: wallet.address, sig, amount })
      if (result.error)
        throw new Error(String(result.error))
      closeModal()
      const delta = Number(result.delta)
      const sign = Number.isFinite(delta) && delta >= 0 ? '+' : ''
      note.value = `质押已调整为 ${formatTrc(result.stake)} TRC（变动 ${sign}${formatTrc(result.delta)}）`
      await load()
      return
    }
    const sig = await signAndSend('exit')
    const result = await rpc<SubmitResult>('exit', { addr: wallet.address, sig })
    if (result.error)
      throw new Error(String(result.error))
    closeModal()
    note.value = '已退出守护，节点停止出块。质押保持不变，可以再加入。'
    await load()
  }
  catch (error) {
    note.value = errorMessage(error, '操作失败')
  }
}
</script>

<template>
  <view>
    <view class="nb-title">
      节点
    </view>
    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view v-if="status && !isMine" class="nb-warn">
      当前钱包{{ wallet.address ? `（${shortText(wallet.address, 10)}）` : '未连接' }}不是这个守护节点，这里只展示。
      换成守护者钱包（{{ shortText(status.address, 10) }}）后才能操作。
    </view>
    <view v-if="note" class="nb-feedback">
      {{ note }}
    </view>

    <template v-if="status">
      <view class="nb-stats">
        <view class="nb-stat">
          <view class="nb-stat-k">
            网络状态
          </view>
          <view class="nb-stat-v">
            {{ nodeStatusText(status.node_status) }}
          </view>
          <view class="nb-stat-s">
            单节点 · 自动出块
          </view>
        </view>
        <view class="nb-stat">
          <view class="nb-stat-k">
            累计出块
          </view>
          <view class="nb-stat-v">
            {{ status.produced }}
          </view>
          <view class="nb-stat-s">
            当前高度 {{ status.height }}
          </view>
        </view>
        <view class="nb-stat">
          <view class="nb-stat-k">
            最近吞吐
          </view>
          <view class="nb-stat-v">
            {{ status.recent_txs }}
          </view>
          <view class="nb-stat-s">
            最近 10 块的交易数
          </view>
        </view>
        <view class="nb-stat">
          <view class="nb-stat-k">
            历史担保量
          </view>
          <view class="nb-stat-v">
            {{ formatTrc(status.endorsed_volume) }}
          </view>
          <view class="nb-stat-s">
            TRC · 累计背书金额
          </view>
        </view>
      </view>

      <view class="nb-card">
        <view class="nb-kv">
          <view class="nb-kv-row">
            <text class="nb-k">验证者地址</text>
            <text class="nb-v nb-mono">{{ addressText(status.address) }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">公钥（压缩）</text>
            <text class="nb-v nb-mono">{{ status.pubkey }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">质押</text>
            <text class="nb-v nb-mono">{{ formatTrc(status.stake) }} TRC</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">槽位</text>
            <text class="nb-v">0 · {{ nodeStatusText(status.node_status) }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">创世哈希</text>
            <text class="nb-v nb-mono">{{ status.genesis }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">状态根</text>
            <text class="nb-v nb-mono">{{ status.state_root }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">待打包</text>
            <text class="nb-v">{{ status.mempool }} 笔</text>
          </view>
        </view>
      </view>

      <view v-if="isMine" class="nb-node-actions">
        <view class="nb-btn" @click="openStake">
          修改质押
        </view>
        <view v-if="status.node_status === 'exited'" class="nb-btn" @click="join">
          加入守护
        </view>
        <view v-else class="nb-btn danger" @click="openExit">
          退出守护
        </view>
      </view>
    </template>

    <view v-if="modalOpen" class="nb-mask" @click="closeModal">
      <view class="nb-dialog" @click.stop>
        <view class="nb-h2">
          {{ modalMode === 'stake' ? '修改质押' : '退出守护' }}
        </view>
        <template v-if="modalMode === 'stake'">
          <view class="nb-kv" style="margin-top: 12px">
            <view class="nb-kv-row">
              <text class="nb-k">当前质押</text>
              <text class="nb-v nb-mono">{{ formatTrc(status?.stake) }} TRC</text>
            </view>
            <view class="nb-kv-row">
              <text class="nb-k">可用余额</text>
              <text class="nb-v nb-mono">{{ formatTrc(balance?.balance) }} TRC</text>
            </view>
          </view>
          <text class="nb-label" style="margin-top: 12px">新的质押总量（TRC）</text>
          <input v-model="stakeInput" class="nb-input" placeholder-class="nb-ph">
          <view class="nb-sub" style="margin-top: 6px">
            最低 1,000 TRC。调低的部分退回可用余额。
          </view>
        </template>
        <template v-else>
          <view class="nb-sub" style="margin-top: 12px">
            退出后本节点停止出块，质押保持不变，可以随时重新加入。
          </view>
          <view class="nb-kv" style="margin-top: 12px">
            <view class="nb-kv-row">
              <text class="nb-k">守护者</text>
              <text class="nb-v nb-mono">{{ addressText(wallet.address) }}</text>
            </view>
            <view class="nb-kv-row">
              <text class="nb-k">当前质押</text>
              <text class="nb-v nb-mono">{{ formatTrc(status?.stake) }} TRC</text>
            </view>
          </view>
        </template>
        <view class="nb-actions">
          <view class="nb-btn ghost" @click="closeModal">
            取消
          </view>
          <view class="nb-btn" :class="{ danger: modalMode === 'exit' }" @click="confirmModal">
            {{ modalMode === 'exit' ? '确认退出' : '确认' }}
          </view>
        </view>
      </view>
    </view>
  </view>
</template>
