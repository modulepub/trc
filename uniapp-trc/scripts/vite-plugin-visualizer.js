import path from 'node:path'
import process from 'node:process'
import { pathToFileURL } from 'node:url'
import { visualizer } from 'rollup-plugin-visualizer'

/** 分析报告默认输出位置（相对项目根目录） */
const REPORT_FILE = './node_modules/.cache/visualizer/stats.html'

/**
 * @description 打包分析报告：生成 stats.html，但不再自动打开浏览器，
 * 只在构建结束时把报告地址打印到控制台底部
 * @param {object} [options]
 * @param {string} [options.filename] - 报告输出路径（相对项目根目录）
 */
export function visualizerReport(options = {}) {
  const { filename = REPORT_FILE } = options
  const reportFile = path.resolve(process.cwd(), filename)

  /** @type {import('vite').Plugin} */
  const reportUrlPlugin = {
    name: 'tg:visualizer-report-url',
    apply: 'build',
    closeBundle() {
      // 延迟一拍，等 vite / uni 自己的构建日志输出完，保证报告地址位于控制台底部
      setTimeout(() => {
        console.log(`\n📦 打包分析报告：${pathToFileURL(reportFile).href}\n`)
      }, 0)
    },
  }

  return [
    visualizer({
      filename,
      open: false,
      gzipSize: true,
      brotliSize: true,
    }),
    reportUrlPlugin,
  ]
}

export default visualizerReport
