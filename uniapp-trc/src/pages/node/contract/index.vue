<script setup lang="ts">
import type { ContractDetail } from '@/pages/node/model'
import { nodeAssetUrl, rpc } from '@/pages/node/api'
import { downloadFile } from '@/pages/node/download'
import { openAccount } from '@/pages/node/nav'
import { copyText, errorMessage, formatTrc } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '合约详情',
    backgroundColor: '#05080f',
  },
})

const data = ref<ContractDetail | null>(null)
const errorText = ref('')

onLoad(async (query) => {
  const q = String(query?.q || '')
  if (!q) {
    errorText.value = '缺少合约 DID'
    return
  }
  try {
    const row = await rpc<ContractDetail>('contract', { q })
    if (row.error) {
      errorText.value = row.error
      return
    }
    data.value = row
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到这个合约')
  }
})

const title = computed(() => {
  if (!data.value)
    return '合约详情'
  return data.value.verified ? (data.value.name || '根合约') : '未登记合约'
})

const codePreview = computed(() => {
  const code = data.value?.code || ''
  return code.length > 4200 ? `${code.slice(0, 4200)}…` : code
})

const storage = computed(() =>
  Object.entries(data.value?.storage || {}).map(([slot, value]) => ({ slot, value })),
)

const verifiedBy = computed(() => {
  const map: Record<string, string> = {
    deployment: '部署记录',
    artifact: 'build 产物核对',
    registered: '手动登记',
    unverified: '未登记',
  }
  return map[data.value?.verified_by || 'unverified'] || '未登记'
})

function did() {
  return data.value?.did || ''
}

function fileBase() {
  const name = (data.value?.verified ? data.value.name : '') || 'contract'
  const safe = name.replace(/[^a-zA-Z0-9_-]/g, '-').replace(/-+/g, '-')
  return `${safe}-${did().slice(-8)}`
}

function downloadCode() {
  if (!did())
    return
  downloadFile(
    nodeAssetUrl(`/contract/${encodeURIComponent(did())}/code`),
    `${fileBase()}.bin`,
  )
}

function downloadSource() {
  if (!did() || !data.value?.source)
    return
  downloadFile(
    nodeAssetUrl(`/contract/${encodeURIComponent(did())}/source`),
    data.value.source.split('/').pop() || `${fileBase()}.sol`,
  )
}

function downloadArtifact() {
  if (!did())
    return
  downloadFile(
    nodeAssetUrl(`/contract/${encodeURIComponent(did())}/artifact`),
    `${fileBase()}.json`,
  )
}
</script>

<template>
  <view>
    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>

    <template v-else-if="data">
      <view class="contract-detail-head">
        <view class="nb-kicker">
          {{ data.verified ? 'EVM / ROOT CONTRACT' : 'EVM / UNVERIFIED' }}
        </view>
        <view class="contract-detail-title">
          {{ title }}
        </view>
        <view class="contract-detail-sub" @click="copyText(did())">
          {{ did() }}
        </view>
        <view class="contract-detail-chips">
          <text class="nb-chip" :class="data.verified ? 'ok' : 'bad'">
            {{ data.verified ? '根合约' : '未验证' }}
          </text>
          <text class="nb-chip">代码 {{ data.code_size ?? '—' }} B</text>
        </view>
      </view>

      <view class="contract-downloads">
        <view class="nb-btn" @click="downloadCode">
          下载 Runtime .bin
        </view>
        <view v-if="data.source" class="nb-btn ghost" @click="downloadSource">
          下载源码 {{ data.source.split('/').pop() }}
        </view>
        <view class="nb-btn ghost" @click="downloadArtifact">
          下载 Artifact .json
        </view>
      </view>

      <view class="nb-card">
        <view class="nb-kv">
          <view class="nb-kv-row">
            <text class="nb-k">根名字</text>
            <text class="nb-v" :class="{ 'nb-muted': !data.verified }">
              {{ data.verified ? title : '未登记（不套壳）' }}
            </text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">名称来源</text>
            <text class="nb-v">{{ verifiedBy }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">DID</text>
            <text class="nb-v nb-mono" @click="copyText(did())">{{ did() }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">部署者</text>
            <text class="nb-v nb-mono nb-link" @click="openAccount(data.deployer || '')">
              {{ data.deployer || '—' }}
            </text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">部署高度</text>
            <text class="nb-v nb-mono">{{ data.created ?? '—' }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">代码大小</text>
            <text class="nb-v nb-mono">{{ data.code_size ?? '—' }} B</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">代码哈希</text>
            <text class="nb-v nb-mono">{{ data.code_hash || '—' }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">源码</text>
            <text class="nb-v nb-mono">{{ data.source || '—' }}</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">余额</text>
            <text class="nb-v nb-mono">{{ formatTrc(data.balance || 0) }} TRC</text>
          </view>
          <view class="nb-kv-row">
            <text class="nb-k">nonce</text>
            <text class="nb-v nb-mono">{{ data.nonce ?? '—' }}</text>
          </view>
        </view>
      </view>

      <view v-if="!data.verified" class="nb-warn">
        未登记合约：运行时没有匹配到本地 build 产物，也没有部署记录。这里不套用任何名字；
        原始 runtime 仍可下载，便于独立核对。
      </view>

      <view class="nb-sec-h">
        <text class="nb-h2">存储（{{ storage.length }}）</text>
      </view>
      <view v-if="!storage.length" class="nb-empty">
        没有存储
      </view>
      <view v-for="item in storage" :key="item.slot" class="nb-item">
        <view class="nb-field grow">
          <text class="nb-k">槽位</text>
          <text class="nb-v nb-mono">{{ item.slot }}</text>
        </view>
        <view class="nb-field grow">
          <text class="nb-k">值</text>
          <text class="nb-v nb-mono">{{ item.value }}</text>
        </view>
      </view>

      <view class="nb-sec-h">
        <text class="nb-h2">字节码（预展示）</text>
        <text class="nb-sub">完整文件请下载</text>
      </view>
      <view class="nb-card contract-code">
        <text class="contract-code-text nb-mono" selectable>{{ codePreview }}</text>
      </view>
    </template>

    <view v-else class="nb-empty">
      正在读取合约…
    </view>
  </view>
</template>
