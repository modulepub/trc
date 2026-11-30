<script setup lang="ts">
import { onHide, onLaunch, onShow } from '@dcloudio/uni-app'
import { navigateToInterceptor } from '@/router/interceptor'
import { selectedTabbarStrategy, TABBAR_STRATEGY_MAP } from '@/tabbar/config'

function hideNativeTabBarIfNoTabStrategy() {
  if (selectedTabbarStrategy !== TABBAR_STRATEGY_MAP.NO_TABBAR)
    return
  uni.hideTabBar({
    animation: false,
    fail: () => {},
  })
}

onLaunch(() => {
  hideNativeTabBarIfNoTabStrategy()
})

onShow((options) => {
  hideNativeTabBarIfNoTabStrategy()
  const path = options?.path ? `/${String(options.path).replace(/^\//, '')}` : ''
  if (!path)
    return
  navigateToInterceptor.invoke({
    url: path,
    query: options?.query as Record<string, string> | undefined,
  })
})

onHide(() => {})
</script>

<style lang="scss"></style>
