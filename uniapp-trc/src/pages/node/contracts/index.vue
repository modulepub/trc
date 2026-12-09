<script setup lang="ts">
import type { ContractRow } from '@/pages/node/model'
import { nodeAssetUrl, rpc } from '@/pages/node/api'
import { downloadFile } from '@/pages/node/download'
import { openContract } from '@/pages/node/nav'
import { errorMessage, formatTrc, shortText } from '@/pages/node/text'

definePage({
  layout: 'node',
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '合约',
    backgroundColor: '#05080f',
  },
})

const list = ref<ContractRow[]>([])
const errorText = ref('')
const loaded = ref(false)
const rootOnly = ref(true)

const roots = computed(() => list.value.filter(item => item.verified))
const unverified = computed(() => list.value.length - roots.value.length)
const visible = computed(() => rootOnly.value ? roots.value : list.value)

onMounted(load)

async function load() {
  try {
    const res = await rpc<{ contracts?: ContractRow[] }>('contracts')
    list.value = res.contracts || []
    errorText.value = ''
  }
  catch (error) {
    errorText.value = errorMessage(error, '读不到合约列表')
  }
  finally {
    loaded.value = true
  }
}

function nameOf(item: ContractRow) {
  return item.verified ? (item.name || item.root_name || '未命名') : '未登记'
}

function didOf(item: ContractRow) {
  return item.did || item.address || ''
}

function fileBase(item: ContractRow) {
  const name = (item.verified ? item.name : '') || 'contract'
  const safe = name.replace(/[^a-zA-Z0-9_-]/g, '-').replace(/-+/g, '-')
  return `${safe}-${didOf(item).slice(-8) || 'download'}`
}

function download(item: ContractRow) {
  const did = didOf(item)
  if (!did)
    return
  downloadFile(
    nodeAssetUrl(`/contract/${encodeURIComponent(did)}/code`),
    `${fileBase(item)}.bin`,
  )
}
</script>

<template>
  <view>
    <view class="contract-page-head">
      <view>
        <view class="nb-kicker">
          EVM / CONTRACTS
        </view>
        <view class="nb-title">
          合约
        </view>
        <view class="nb-sub">
          根名字来自部署记录或 build 产物的运行时核对；未登记合约不套用名字，默认折叠，代码仍可下载核对。
        </view>
      </view>
      <view class="contract-counts">
        <view class="nb-chip">
          根合约 <text>{{ roots.length }}</text>
        </view>
        <view class="nb-chip">
          共 <text>{{ list.length }}</text>
        </view>
      </view>
    </view>

    <view v-if="errorText" class="nb-error">
      {{ errorText }}
    </view>
    <view v-else-if="loaded && !list.length" class="nb-empty">
      还没有部署合约。
    </view>

    <template v-else>
      <view class="contract-toolbar">
        <view class="contract-tabs">
          <view class="contract-tab" :class="{ on: rootOnly }" @click="rootOnly = true">
            根合约 <text>{{ roots.length }}</text>
          </view>
          <view class="contract-tab" :class="{ on: !rootOnly }" @click="rootOnly = false">
            全部 <text>{{ list.length }}</text>
          </view>
        </view>
        <text class="contract-note">{{ rootOnly ? `已隐藏 ${unverified} 个未登记合约` : '未登记合约不套用名字' }}</text>
      </view>

      <view class="contract-list">
        <view
          v-for="item in visible"
          :key="didOf(item)"
          class="contract-row"
          :class="{ unverified: !item.verified }"
          @click="openContract(didOf(item))"
        >
          <view class="contract-row-head">
            <view class="contract-name-line">
              <text class="contract-name">{{ nameOf(item) }}</text>
              <text class="contract-badge" :class="item.verified ? 'root' : 'ghost'">
                {{ item.verified ? '根合约' : '未验证' }}
              </text>
            </view>
            <view class="contract-download" @click.stop="download(item)">
              下载代码
            </view>
          </view>
          <view class="contract-did">
            {{ shortText(didOf(item), 31) }}
          </view>
          <view class="contract-meta">
            <view class="contract-meta-item">
              <text class="k">代码</text>
              <text class="v nb-mono">{{ item.code_size ?? '—' }} B</text>
            </view>
            <view class="contract-meta-item">
              <text class="k">余额</text>
              <text class="v nb-mono">{{ formatTrc(item.balance || 0) }} TRC</text>
            </view>
            <view class="contract-meta-item">
              <text class="k">部署高度</text>
              <text class="v nb-mono">{{ item.created ?? '—' }}</text>
            </view>
            <view class="contract-meta-item grow">
              <text class="k">部署者</text>
              <text class="v nb-mono">{{ shortText(item.deployer || '—', 14) }}</text>
            </view>
          </view>
        </view>
      </view>

      <view class="contract-foot-note">
        根名字来自 <text class="nb-mono">contracts/build</text> 的运行时核对（忽略 immutable 槽位与 metadata）；
        未登记合约不伪造名称。
      </view>
    </template>
  </view>
</template>
