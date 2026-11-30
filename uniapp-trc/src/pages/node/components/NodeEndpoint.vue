<script setup lang="ts">
import { nodeBase, switchNode } from '@/pages/node/api'
import { errorMessage } from '@/pages/node/text'

const editing = ref(false)
const draft = ref('')
const saving = ref(false)
const emit = defineEmits<{ changed: [] }>()

function begin() {
  draft.value = nodeBase.value
  editing.value = true
}

async function save() {
  if (saving.value)
    return
  saving.value = true
  try {
    await switchNode(draft.value)
    editing.value = false
    emit('changed')
    uni.showToast({ title: '已切换节点', icon: 'none' })
  }
  catch (error) {
    uni.showToast({ title: errorMessage(error, '切换失败'), icon: 'none' })
  }
  finally {
    saving.value = false
  }
}
</script>

<template>
  <view class="nb-endpoint">
    <template v-if="!editing">
      <text class="nb-mono nb-sub">{{ nodeBase }}</text>
      <view class="nb-btn ghost" @click="begin">
        切换节点
      </view>
    </template>
    <view v-else class="nb-search">
      <view class="nb-input-wrap">
        <input
          v-model="draft"
          class="nb-input"
          placeholder="http://127.0.0.1:8787"
          placeholder-class="nb-ph"
          confirm-type="done"
          @confirm="save"
        >
      </view>
      <view class="nb-btn" :class="{ disabled: saving }" @click="save">
        确认
      </view>
      <view class="nb-btn ghost" @click="editing = false">
        取消
      </view>
    </view>
  </view>
</template>
