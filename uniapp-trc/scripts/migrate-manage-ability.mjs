/**
 * 将 components 对应前端模块迁入 ability/，并重组菜单树到「核心能力」下。
 * 一次性迁移脚本：node ./scripts/migrate-manage-ability.mjs
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(__dirname, '..')
const manageDir = path.join(root, 'src/pages/manage')

/** 对应 spring-boot-starter-components 的前端目录 */
const ABILITY_DIRS = [
  'sys',
  'monitor',
  'ai',
  'verification',
  'trade',
  'distribution',
  'wx',
  'im',
  'cms',
  'file',
  'config',
  'form',
  'quartz',
  'sms',
]

/** 一级菜单 perUrl → 迁入核心能力（children 的 leaf perUrl 会加 ability/ 前缀） */
const ABILITY_TOP_MENUS = new Set([
  'setting',
  'ai',
  'verification',
  'trade',
  'distribution',
  'wx',
  'im',
  'cms',
  'file',
  'form',
  'quartz',
  'sms',
])

function walkFiles(dir, out = []) {
  if (!fs.existsSync(dir))
    return out
  for (const name of fs.readdirSync(dir)) {
    const full = path.join(dir, name)
    const stat = fs.statSync(full)
    if (stat.isDirectory()) {
      if (name === '_legacy' || name === 'node_modules')
        continue
      walkFiles(full, out)
    }
    else {
      out.push(full)
    }
  }
  return out
}

function copyDirRecursive(from, to) {
  fs.mkdirSync(to, { recursive: true })
  for (const name of fs.readdirSync(from)) {
    const src = path.join(from, name)
    const dest = path.join(to, name)
    const stat = fs.statSync(src)
    if (stat.isDirectory())
      copyDirRecursive(src, dest)
    else
      fs.copyFileSync(src, dest)
  }
}

function rmDirRecursive(dir) {
  if (!fs.existsSync(dir))
    return
  for (const name of fs.readdirSync(dir)) {
    const full = path.join(dir, name)
    if (fs.statSync(full).isDirectory())
      rmDirRecursive(full)
    else
      fs.unlinkSync(full)
  }
  fs.rmdirSync(dir)
}

function moveAbilityDirs() {
  const abilityRoot = path.join(manageDir, 'ability')
  fs.mkdirSync(abilityRoot, { recursive: true })
  for (const dir of ABILITY_DIRS) {
    const from = path.join(manageDir, dir)
    const to = path.join(abilityRoot, dir)
    if (!fs.existsSync(from)) {
      console.warn(`[skip] missing dir: ${dir}`)
      continue
    }
    if (fs.existsSync(to)) {
      console.warn(`[exists] ability/${dir}, removing source if duplicate`)
      // 若目标已有内容且源仍在，优先保留目标，删源
      try {
        rmDirRecursive(from)
        console.log(`[cleanup] removed source ${dir}`)
      }
      catch (e) {
        console.warn(`[warn] cannot remove source ${dir}: ${e.message}`)
      }
      continue
    }
    try {
      fs.renameSync(from, to)
      console.log(`[move] ${dir} -> ability/${dir}`)
    }
    catch {
      copyDirRecursive(from, to)
      try {
        rmDirRecursive(from)
        console.log(`[copy+rm] ${dir} -> ability/${dir}`)
      }
      catch (e) {
        console.warn(`[copied] ${dir} but source still locked: ${e.message}`)
      }
    }
  }
}

function prefixLeafPerUrl(perUrl) {
  if (!perUrl || perUrl === 'index' || perUrl.startsWith('ability/'))
    return perUrl
  // 业务目录不改
  if (
    perUrl.startsWith('dating/')
    || perUrl.startsWith('customer/')
    || perUrl.startsWith('parentled/')
    || perUrl.startsWith('workstation/')
    || perUrl.startsWith('log/')
  ) {
    return perUrl
  }
  for (const dir of ABILITY_DIRS) {
    if (perUrl === dir || perUrl.startsWith(`${dir}/`))
      return `ability/${perUrl}`
  }
  return perUrl
}

function rewriteMenuNode(node, forceAbilityChildren = false) {
  const next = { ...node }
  if (next.children?.length) {
    next.children = next.children.map(child => rewriteMenuNode(child, forceAbilityChildren || ABILITY_TOP_MENUS.has(node.perUrl)))
  }
  else if (forceAbilityChildren || ABILITY_TOP_MENUS.has(node.perUrl)) {
    next.perUrl = prefixLeafPerUrl(next.perUrl)
  }
  else if (next.perUrl?.endsWith('/index')) {
    next.perUrl = prefixLeafPerUrl(next.perUrl)
  }
  return next
}

function restructureMenuTree() {
  const menuPath = path.join(manageDir, 'feature-map/menu-tree.json')
  const catalog = JSON.parse(fs.readFileSync(menuPath, 'utf8'))
  const system = catalog.systems[0]
  const menus = system.menus || []

  const keep = []
  const abilityChildren = []

  for (const menu of menus) {
    if (menu.perUrl === 'ability') {
      // 已迁移过
      keep.push(menu)
      continue
    }
    if (ABILITY_TOP_MENUS.has(menu.perUrl)) {
      const rewritten = rewriteMenuNode(menu, true)
      // 一级目录本身也加 ability/ 前缀，避免与业务冲突
      rewritten.perUrl = menu.perUrl === 'setting'
        ? 'ability/setting'
        : `ability/${menu.perUrl}`
      abilityChildren.push(rewritten)
    }
    else {
      // dating 下可能混有 customer 叶节点，不改 perUrl
      keep.push(rewriteMenuNode(menu, false))
    }
  }

  // 避免重复插入
  const hasAbility = keep.some(m => m.perUrl === 'ability')
  if (!hasAbility && abilityChildren.length) {
    keep.splice(1, 0, {
      perName: '核心能力',
      perUrl: 'ability',
      perIcon: 'icon-appstore',
      perTypeCode: '0',
      seqNo: 10,
      children: abilityChildren.map((m, i) => ({ ...m, seqNo: m.seqNo ?? i + 1 })),
    })
  }

  system.menus = keep
  fs.writeFileSync(menuPath, `${JSON.stringify(catalog, null, 2)}\n`)
  console.log(`[menu] 核心能力子菜单 ${abilityChildren.length} 个，一级菜单共 ${keep.length} 个`)
}

function rewriteSourceImports() {
  const exts = new Set(['.vue', '.ts', '.js', '.mjs', '.md', '.json'])
  const files = walkFiles(manageDir).filter(f => exts.has(path.extname(f)))
  // 也改 scripts
  files.push(
    path.join(root, 'scripts/generate-manage-pages.mjs'),
  )

  const modulePattern = ABILITY_DIRS.join('|')
  const reManageImport = new RegExp(`@manage/(${modulePattern})/`, 'g')
  const reGetConfig = new RegExp(`getManagePageConfig\\(['"]((?:${modulePattern})/[^'"]+)['"]\\)`, 'g')
  const reBarePerUrl = new RegExp(`(['"])((?:${modulePattern})/(?:[^'"]+)/index)\\1`, 'g')

  let changed = 0
  for (const file of files) {
    // 不要改 _legacy
    if (file.includes(`${path.sep}_legacy${path.sep}`))
      continue
    let src = fs.readFileSync(file, 'utf8')
    const before = src

    src = src.replace(reManageImport, '@manage/ability/$1/')
    src = src.replace(reGetConfig, (_m, perUrl) => `getManagePageConfig('ability/${perUrl}')`)

    // manage-pages / generate 脚本里的 perUrl 字面量（跳过 menu-tree，已由 restructure 处理）
    if (
      file.endsWith('manage-pages.ts')
      || file.endsWith('generate-manage-pages.mjs')
    ) {
      src = src.replace(reBarePerUrl, (_m, q, perUrl) => {
        if (perUrl.startsWith('ability/'))
          return `${q}${perUrl}${q}`
        return `${q}ability/${perUrl}${q}`
      })
    }

    if (src !== before) {
      fs.writeFileSync(file, src)
      changed++
    }
  }
  console.log(`[rewrite] updated ${changed} files`)
}

function patchGenerateScript() {
  const file = path.join(root, 'scripts/generate-manage-pages.mjs')
  let src = fs.readFileSync(file, 'utf8')

  if (!src.includes('function toLegacyPerUrl')) {
    src = src.replace(
      'function walkMenus(menus, out = []) {',
      `function toLegacyPerUrl(perUrl) {
  return perUrl?.startsWith('ability/') ? perUrl.slice('ability/'.length) : perUrl
}

function walkMenus(menus, out = []) {`,
    )
    src = src.replace(
      'const legacy = extractFromLegacy(perUrl)',
      'const legacy = extractFromLegacy(toLegacyPerUrl(perUrl))',
    )
    src = src.replace(
      "showAdd: !['monitor/user/index', 'sys/userCancellation/index'].includes(perUrl),",
      "showAdd: !['ability/monitor/user/index', 'ability/sys/userCancellation/index'].includes(perUrl),",
    )
    // 已存在的页面不要被生成器覆盖
    src = src.replace(
      `for (const cfg of configs) {
  if (CUSTOM_HANDWRITTEN_PAGES.has(cfg.perUrl))
    continue
  const pageDir = path.join(manageDir, path.dirname(cfg.perUrl))
  fs.mkdirSync(pageDir, { recursive: true })
  const vue = `,
      `for (const cfg of configs) {
  if (CUSTOM_HANDWRITTEN_PAGES.has(cfg.perUrl))
    continue
  const pageDir = path.join(manageDir, path.dirname(cfg.perUrl))
  const pageFile = path.join(pageDir, 'index.vue')
  if (fs.existsSync(pageFile))
    continue
  fs.mkdirSync(pageDir, { recursive: true })
  const vue = `,
    )
    src = src.replace(
      "fs.writeFileSync(path.join(pageDir, 'index.vue'), vue)",
      'fs.writeFileSync(pageFile, vue)',
    )
  }

  // complex 判定里的 sys 路径在 extractFromLegacy 里用的是 legacy perUrl，保持 sys/ 即可
  fs.writeFileSync(file, src)
  console.log('[patch] generate-manage-pages.mjs')
}

function rewriteManagePagesTs() {
  const file = path.join(manageDir, 'constants/manage-pages.ts')
  if (!fs.existsSync(file))
    return
  let src = fs.readFileSync(file, 'utf8')
  const modulePattern = ABILITY_DIRS.join('|')
  const reKey = new RegExp(`"(${modulePattern})/`, 'g')
  const reUni = new RegExp(`"pages/manage/(${modulePattern})/`, 'g')
  const rePerUrlField = new RegExp(`"perUrl": "(${modulePattern})/`, 'g')

  src = src.replace(reKey, '"ability/$1/')
  src = src.replace(reUni, '"pages/manage/ability/$1/')
  // perUrl field already covered by reKey if keys were replaced first... 
  // Actually Object keys and perUrl fields both use "sys/ - first replace adds ability/ to all.
  // But double-prefix risk if run twice:
  src = src.replace(/ability\/ability\//g, 'ability/')

  fs.writeFileSync(file, src)
  console.log('[rewrite] manage-pages.ts prefixes')
}

moveAbilityDirs()
restructureMenuTree()
rewriteSourceImports()
patchGenerateScript()
console.log('done')

// Allow running menu/import steps only:
// node ./scripts/migrate-manage-ability.mjs --skip-move
if (process.argv.includes('--skip-move')) {
  // no-op: moveAbilityDirs already skips missing/existing
}
