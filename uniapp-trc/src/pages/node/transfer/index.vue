<script setup lang="ts">
import type { AccountInfo, ChainStatus, SignPrep, SubmitResult, TxSummary } from '@/pages/node/model'
import NodeEndpoint from '@/pages/node/components/NodeEndpoint.vue'
import { rpc } from '@/pages/node/api'
import { openBlock, openTx } from '@/pages/node/nav'
import { usePoll } from '@/pages/node/poll'
import { addressBare, addressText, errorMessage, formatTrc, parseTrc, shortText, txStatus } from '@/pages/node/text'
import { wallet, walletSign } from '@/pages/node/wallet'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '转账',
    backgroundColor: '#0b0e13',
  },
})

const status = ref<ChainStatus | null>(null)
const balance = ref<AccountInfo | null>(null)
const history = ref<TxSummary[]>([])
const to = ref('')
const amount = ref('')
const feedback = ref('')
const sending = ref(false)
const errorText = ref('')

async function refresh() {
  try {
    const chain = await rpc<ChainStatus>('status')
    status.value = chain
    const who = wallet.address || chain.address || ''
    if (!who) {
      balance.value = null
      history.value = []
    }
    else {
      const account = await rpc<AccountInfo>('account', { q: who })
      balance.value = account.error ? null : account
      history.value = account.history?.slice(0, 10) || []
    }
    errorText.value = ''
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到节点状态')
  }
}

usePoll(refresh, 3000)

function chainReady() {
  return String(wallet.chainId).toLowerCase() === '0x1b59'
}

function direction(item: TxSummary) {
  const mine = wallet.address || status.value?.address || ''
  if (addressBare(item.from) === addressBare(mine))
    return `转出 → ${shortText(addressText(item.to), 8)}`
  return `转入 ← ${shortText(addressText(item.from), 8)}`
}

async function send() {
  if (sending.value)
    return
  feedback.value = ''
  if (!wallet.address) {
    feedback.value = '先到右上角「我的」连接钱包'
    return
  }
  sending.value = true
  try {
    const chain = await rpc<ChainStatus>('status')
    status.value = chain
    if (!chain.can_endorse) {
      feedback.value = `当前节点不能受理交易：${chain.endorse_reason || '未知原因'}。请切换到可背书的守护节点。`
      return
    }
    const toAddr = addressBare(to.value)
    const amt = parseTrc(amount.value)
    if (!/^[0-9a-f]{40}$/.test(toAddr)) {
      feedback.value = '收款地址需要是 40 位十六进制'
      return
    }
    if (!amt || amt === '0') {
      feedback.value = '金额要大于 0'
      return
    }
    for (let attempt = 0; attempt < 2; attempt++) {
      const prep = await rpc<SignPrep>('prepare', {
        from: wallet.address,
        to: toAddr,
        amount: amt,
        endorser: chain.address,
      })
      if (prep.error) {
        feedback.value = `失败：${prep.error}`
        return
      }
      feedback.value = `请在钱包里确认：转出 ${formatTrc(amt)} TRC 到 ${addressText(toAddr)}，手续费约 1.0005 TRC`
      let sig = ''
      try {
        sig = await walletSign(prep.sign_message || '')
      }
      catch (error) {
        feedback.value = `签名没有完成：${errorMessage(error, '已取消')}`
        return
      }
      const tx = {
        from: prep.from,
        to: prep.to,
        amount: prep.amount,
        nonce: prep.nonce,
        gas_limit: prep.gas_limit,
        gas_price: prep.gas_price,
        sig,
        scheme: 'personal',
      }
      const checked = await rpc<SubmitResult>('check_sig', { tx })
      if (!checked.ok) {
        feedback.value = '签名和这笔交易对不上。请在 MetaMask 里拒绝全部待确认请求，刷新后再提交一次。'
        return
      }
      const submitted = await rpc<SubmitResult>('submit', { tx })
      if (!submitted.error) {
        feedback.value = `已提交，交易哈希 ${submitted.txid}。节点会自动出块。`
        await refresh()
        return
      }
      const message = typeof submitted.error === 'string' ? submitted.error : JSON.stringify(submitted.error)
      if (/nonce mismatch/i.test(message) && attempt === 0) {
        feedback.value = '链上 nonce 刚变了，正在重新准备，请在钱包里再确认一次。'
        continue
      }
      feedback.value = /bad signature/i.test(message)
        ? '签名校验没过。请在 MetaMask 里拒绝全部旧请求，刷新后再试。'
        : `失败：${message}`
      return
    }
  }
  catch (error) {
    feedback.value = errorMessage(error, '提交失败')
  }
  finally {
    sending.value = false
  }
}
</script>

<template>
  <view>
    <view class="nb-title">
      转账
    </view>
    <view class="nb-warn">
      本页不保存私钥。交易由钱包签名，页面只负责取摘要，再把签名交给节点。
    </view>
    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view class="nb-stats">
      <view class="nb-stat">
        <view class="nb-stat-k">
          钱包
        </view>
        <view class="nb-stat-v nb-mono" style="font-size: 14px">
          {{ wallet.address || '未连接' }}
        </view>
        <view class="nb-stat-s">
          <template v-if="wallet.address">
            MetaMask · 链 {{ wallet.chainId || '未知' }}{{ chainReady() ? '（TRC）' : '（还没切到 TRC，签名仍可用）' }}
          </template>
          <template v-else>
            到右上角「我的」连接
          </template>
        </view>
      </view>
      <view class="nb-stat">
        <view class="nb-stat-k">
          余额
        </view>
        <view class="nb-stat-v">
          {{ formatTrc(balance?.balance) }}
        </view>
        <view class="nb-stat-s">
          TRC · nonce {{ balance?.nonce ?? '—' }}
        </view>
      </view>
    </view>

    <view class="nb-form">
      <view>
        <text class="nb-label">收款地址</text>
        <view class="nb-input-wrap" style="flex-basis: 100%">
          <input v-model="to" class="nb-input" placeholder="0x 或 40 位十六进制" placeholder-class="nb-ph">
        </view>
      </view>
      <view>
        <text class="nb-label">金额（TRC）</text>
        <view class="nb-input-wrap" style="flex-basis: 100%">
          <input v-model="amount" class="nb-input" placeholder="例如 1.5" placeholder-class="nb-ph">
        </view>
      </view>
      <view class="nb-btn block" :class="{ disabled: sending }" @click="send">
        {{ sending ? '等待钱包确认…' : '请钱包签名并提交' }}
      </view>
    </view>

    <view v-if="status" class="nb-card">
      <view class="nb-stat-k">
        背书节点
      </view>
      <view class="nb-stat-v nb-mono" style="font-size: 14px">
        {{ addressText(status.address) }}
      </view>
      <view class="nb-stat-s">
        {{ status.can_endorse ? `可受理 · 单笔额度 ${formatTrc(status.capacity)} TRC` : `不可受理：${status.endorse_reason}` }}
      </view>
      <NodeEndpoint @changed="refresh" />
    </view>
    <view v-if="feedback" class="nb-feedback">
      {{ feedback }}
    </view>

    <view class="nb-sec-h">
      <text class="nb-h2">最近的转账</text>
    </view>
    <view v-if="!history.length" class="nb-empty">
      还没有转账
    </view>
    <view v-for="item in history" :key="item.txid" class="nb-item">
      <view class="nb-field grow" @click="openTx(item.txid)">
        <text class="nb-k">交易哈希</text>
        <text class="nb-v nb-link nb-mono">{{ shortText(item.txid) }}</text>
      </view>
      <view class="nb-field grow">
        <text class="nb-k">方向</text>
        <text class="nb-v">{{ direction(item) }}</text>
      </view>
      <view class="nb-field">
        <text class="nb-k">金额</text>
        <text class="nb-v nb-mono">{{ formatTrc(item.amount) }} TRC</text>
      </view>
      <view class="nb-field">
        <text class="nb-k">手续费</text>
        <text class="nb-v nb-mono">{{ formatTrc(item.fee) }} TRC</text>
      </view>
      <view class="nb-field">
        <text class="nb-k">状态</text>
        <text class="nb-pill" :class="txStatus(item.status).tone">{{ txStatus(item.status).text }}</text>
      </view>
      <view class="nb-field">
        <text class="nb-k">块</text>
        <text v-if="item.height !== undefined && item.height !== ''" class="nb-v nb-link nb-mono" @click="openBlock(item.height)">{{ item.height }}</text>
        <text v-else class="nb-v">待打包</text>
      </view>
    </view>
  </view>
</template>
