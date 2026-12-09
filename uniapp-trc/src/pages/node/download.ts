/** 合约文件下载：H5 用浏览器下载，App / 小程序落临时文件再保存。 */
export function downloadFile(url: string, filename: string) {
  // #ifdef H5
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.rel = 'noopener'
  a.style.display = 'none'
  document.body.appendChild(a)
  a.click()
  a.remove()
  // #endif

  // #ifndef H5
  uni.showLoading({ title: '下载中' })
  uni.downloadFile({
    url,
    success(res) {
      if (res.statusCode !== 200) {
        uni.hideLoading()
        uni.showToast({ title: '下载失败', icon: 'none' })
        return
      }
      uni.saveFile({
        tempFilePath: res.tempFilePath,
        success() {
          uni.hideLoading()
          uni.showToast({ title: '已保存', icon: 'none' })
        },
        fail() {
          uni.hideLoading()
          uni.showToast({ title: '保存失败', icon: 'none' })
        },
      })
    },
    fail() {
      uni.hideLoading()
      uni.showToast({ title: '连不上节点', icon: 'none' })
    },
  })
  // #endif
}
