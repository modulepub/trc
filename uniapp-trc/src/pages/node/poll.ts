import { onUnmounted } from 'vue'
import { onHide, onShow } from '@dcloudio/uni-app'

/** 页面可见时轮询，离开或卸载就停，避免 App 在后台一直请求 */
export function usePoll(run: () => void | Promise<void>, intervalMs: number, active: () => boolean = () => true) {
  let timer: ReturnType<typeof setInterval> | null = null

  function stop() {
    if (!timer)
      return
    clearInterval(timer)
    timer = null
  }

  function start() {
    stop()
    if (!active())
      return
    void run()
    timer = setInterval(() => {
      if (active())
        void run()
    }, intervalMs)
  }

  onShow(start)
  onHide(stop)
  onUnmounted(stop)
}
