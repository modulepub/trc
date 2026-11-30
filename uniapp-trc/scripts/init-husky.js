/**
 * unibest 模板默认会 git init + husky；在 tg-boot monorepo 中会导致 tg-matchmaker-h5 下出现嵌套 .git，
 * IDE 识别为子仓库、无法在外层正常提交。此处若 Git 根目录不是本目录，则跳过。
 */
import { execSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const projectRoot = path.resolve(__dirname, '..')

function hasDotGit(dir) {
  return fs.existsSync(path.join(dir, '.git'))
}

function getGitTopLevel(startDir) {
  try {
    return execSync('git rev-parse --show-toplevel', {
      cwd: startDir,
      encoding: 'utf8',
    })
      .trim()
      .replace(/\\/g, '/')
  } catch {
    return null
  }
}

const top = getGitTopLevel(projectRoot)
const rootNorm = path.resolve(projectRoot).replace(/\\/g, '/')

if (top && top.toLowerCase() !== rootNorm.toLowerCase()) {
  console.log(`[init-husky] Monorepo 检测到 Git 根目录为：${top}`)
  console.log('[init-husky] 跳过在当前目录执行 git init / husky，避免嵌套仓库。')
  process.exit(0)
}

if (!hasDotGit(projectRoot)) {
  execSync('git init', { cwd: projectRoot, stdio: 'inherit' })
}

execSync('husky', { cwd: projectRoot, stdio: 'inherit' })
