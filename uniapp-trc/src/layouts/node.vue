<script setup lang="ts">
import { activeKey, DOCS_WHITEPAPER, GIT_REPO, MINE_PATH, NODE_MENUS, openExternal, openMenu } from '@/pages/node/nav'
import { shortText } from '@/pages/node/text'
import { autoConnect, connectWallet, disconnectWallet, hasWalletProvider, wallet } from '@/pages/node/wallet'
import '@/pages/node/node.scss'

const active = ref('')
const canBack = ref(false)
const inset = ref(0)
const menuOpen = ref(false)

function sync() {
  active.value = activeKey()
  canBack.value = getCurrentPages().length > 1
}

onShow(() => {
  sync()
  menuOpen.value = false
})

onMounted(() => {
  inset.value = uni.getSystemInfoSync().statusBarHeight || 0
  sync()
  void autoConnect()
})

function toggleMenu() {
  menuOpen.value = !menuOpen.value
}

function back() {
  uni.navigateBack()
}

function onConnect() {
  menuOpen.value = false
  void connectWallet()
}

async function onDisconnect() {
  menuOpen.value = false
  await disconnectWallet()
}

function openMine() {
  menuOpen.value = false
  openMenu(MINE_PATH)
}

function walletLabel() {
  return wallet.address ? shortText(wallet.address, 10, 6) : '连接钱包'
}

function providerTag() {
  if (!hasWalletProvider())
    return '未安装'
  return wallet.address ? '已连接' : '连接'
}
</script>

<template>
  <view class="nb-app">
    <view class="nb-top" :style="{ paddingTop: `${inset}px` }">
      <view class="nb-bar">
        <view v-if="canBack" class="nb-back" @click="back">
          返回
        </view>
        <view class="nb-brand" @click="openMenu('/pages/node/index')">
          <view class="nb-brand-mark">
            <view class="nb-dot" />
          </view>
          <text class="nb-brand-name">TRC 时间长河</text>
        </view>
        <view class="nb-nav">
          <view
            v-for="item in NODE_MENUS"
            :key="item.key"
            class="nb-nav-item"
            :class="{ on: active === item.key }"
            @click="openMenu(item.path)"
          >
            {{ item.label }}
          </view>
        </view>
        <view class="nb-tools">
          <view class="nb-tool" @click="openExternal(DOCS_WHITEPAPER)">
            文档 <text>↗</text>
          </view>
          <view class="nb-tool" @click="openExternal(GIT_REPO)">
            Git <text>↗</text>
          </view>
        </view>
        <view class="nb-wallet">
          <view class="nb-btn" @click.stop="toggleMenu">
            {{ walletLabel() }}
          </view>
          <view v-if="menuOpen" class="nb-menu" @click.stop>
            <view class="nb-menu-item" @click="onConnect">
              <text>MetaMask</text>
              <text class="nb-menu-tag">{{ providerTag() }}</text>
            </view>
            <view v-if="wallet.address" class="nb-menu-item" @click="onDisconnect">
              <text>断开连接</text>
              <text class="nb-menu-tag">{{ shortText(wallet.address, 6, 4) }}</text>
            </view>
            <view class="nb-menu-item" :class="{ on: active === 'mine' }" @click="openMine">
              <text>我的</text>
              <text class="nb-menu-tag">地址与节点</text>
            </view>
          </view>
        </view>
      </view>
    </view>
    <view class="nb-main" @click="menuOpen = false">
      <slot />
    </view>
  </view>
</template>
