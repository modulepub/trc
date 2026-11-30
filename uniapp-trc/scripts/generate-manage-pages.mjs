import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(__dirname, '..')
const manageDir = path.join(root, 'src/pages/manage')
const legacyDir = path.join(manageDir, '_legacy/views')
const menuTree = JSON.parse(
  fs.readFileSync(path.join(manageDir, 'feature-map/menu-tree.json'), 'utf8'),
)

function toLegacyPerUrl(perUrl) {
  return perUrl?.startsWith('ability/') ? perUrl.slice('ability/'.length) : perUrl
}

function walkMenus(menus, out = []) {
  for (const m of menus || []) {
    if (m.perUrl?.endsWith('/index') && (!m.children || !m.children.length))
      out.push(m)
    if (m.children?.length)
      walkMenus(m.children, out)
  }
  return out
}

function extractFromLegacy(perUrl) {
  const file = path.join(legacyDir, `${perUrl}.vue`)
  if (!fs.existsSync(file))
    return {}

  const src = fs.readFileSync(file, 'utf8')
  let dataListUrl = src.match(/dataListUrl:\s*['"]([^'"]+)['"]/)?.[1] || null
  let deleteUrl = src.match(/deleteUrl:\s*['"]([^'"]+)['"]/)?.[1] || null
  const primaryKey = src.match(/primaryKey:\s*['"]([^'"]+)['"]/)?.[1] || 'id'

  if (!dataListUrl) {
    const listGet = src.match(/service\.get\(\s*['"](\/mgt\/[^'"]*(?:list|listTree)[^'"]*)['"]/)?.[1]
    if (listGet && !listGet.includes('listTree'))
      dataListUrl = listGet
  }
  if (!deleteUrl)
    deleteUrl = src.match(/service\.post\(\s*['"](\/mgt\/[^'"]*delete[^'"]*)['"]/)?.[1] || null

  const queryFields = []
  const qBlock = src.match(/queryForm:\s*\{([\s\S]*?)\n\t\}/)?.[1]
  if (qBlock) {
    for (const m of qBlock.matchAll(/(\w+):\s*(?:null|''|"")/g))
      queryFields.push({ key: m[1], label: m[1] })
  }

  for (const m of src.matchAll(/<el-input[\s\S]*?v-model="state\.queryForm\.(\w+)"[\s\S]*?placeholder="([^"]+)"/g))
    upsertField(queryFields, m[1], m[2])
  for (const m of src.matchAll(/<tg-dict-select[\s\S]*?v-model="state\.queryForm\.(\w+)"[\s\S]*?(?:placeholder="([^"]+)")?[\s\S]*?dict-code="([^"]+)"/g))
    upsertField(queryFields, m[1], m[2] || m[1], m[3])

  const columns = []
  for (const m of src.matchAll(/<tg-dict-column[^>]*prop="([^"]+)"[^>]*label="([^"]+)"[^>]*dict-code="([^"]+)"/g))
    columns.push({ key: m[1], label: m[2], dictCode: m[3] })
  for (const m of src.matchAll(/<el-table-column[^>]*prop="([^"]+)"[^>]*label="([^"]+)"/g)) {
    if (m[1] === 'selection')
      continue
    if (columns.some(c => c.key === m[1]))
      continue
    const dictCode = src.includes(`dict-code="${m[1]}"`) ? m[1] : undefined
    columns.push({ key: m[1], label: m[2], dictCode })
  }

  const hasOrgTree = /tg-data-tree-left|MgOrgTree/i.test(src)
  if (hasOrgTree)
    queryFields.splice(0, queryFields.length, ...queryFields.filter(f => f.key !== 'orgCode'))

  const complex = /tg-data-tree-left|el-tabs|message-center|menu-editor|test-moderate|cron-builder|customerListTab|tree-props|listTree/i.test(src)
    || perUrl.includes('imMessageCenter')
    || perUrl.includes('wxMpMessage')
    || perUrl.includes('aiChatDemo')
    || perUrl === 'ability/sys/menu/index'
    || perUrl === 'ability/sys/org/index'

  return { dataListUrl, deleteUrl, primaryKey, queryFields, columns, complex }
}

function upsertField(fields, key, label, dictCode) {
  const hit = fields.find(f => f.key === key)
  if (hit) {
    hit.label = label
    if (dictCode)
      hit.dictCode = dictCode
  }
  else {
    fields.push({ key, label, dictCode })
  }
}

function enrichQueryLabels(fields, perUrl) {
  const labelMap = {
    userName: '用户名', userCode: '用户编码', userPhone: '手机号', userTags: '标签',
    userRegEntryCode: '注册入口', userLoginRestrictStatusCode: '限制登录', userSexCode: '性别',
    name: '名称', mkName: '红娘姓名', cusCode: '客户编号', cusName: '客户姓名', keyword: '关键词',
  }
  return fields
    .filter(f => f.key !== 'orgCode')
    .map(f => ({
      ...f,
      label: labelMap[f.key] || f.label || f.key,
      dictCode: f.dictCode || undefined,
    }))
}

const PAGE_OVERRIDES = {
  'ability/ai/aiChatDemo/index': { dataListUrl: null, complex: true },
  'customer/customer/index': {
    dataListUrl: '/mgt/customer/customer/list',
    deleteUrl: '/mgt/customer/customer/delete',
    complex: false,
    emptyHint: null,
  },
  'ability/sys/org/index': { dataListUrl: null, complex: false },
  'ability/sys/user/index': {
    complex: false,
    columns: [
      { key: 'userAvatar', label: '头像' },
      { key: 'userRealName', label: '姓名' },
      { key: 'userName', label: '用户名' },
      { key: 'userCode', label: '用户编码' },
      { key: 'userPhone', label: '手机号' },
      { key: 'userRegEntryCode', label: '注册入口', dictCode: 'userRegEntryCode' },
      { key: 'userTagList', label: '标签' },
      { key: 'userOrgNames', label: '所属机构' },
      { key: 'userLoginRestrictStatusCode', label: '限制登录', dictCode: 'userLoginRestrictStatusCode' },
      { key: 'createTime', label: '创建时间' },
    ],
  },
  'ability/verification/cmRecord/index': { complex: false },
  'ability/im/imMessageCenter/index': { dataListUrl: null, complex: false, emptyHint: null },
  'parentled/plTeacherPost/index': {
    dataListUrl: '/mgt/parentled/plTeacherPost/list',
    deleteUrl: '/mgt/parentled/plTeacherPost/delete',
    primaryKey: 'plTeacherPostCode',
    complex: false,
    emptyHint: null,
    queryFields: [
      { key: 'plTeacherName', label: '老师姓名' },
      { key: 'plTeacherPostMediaTypeCode', label: '媒体类型' },
      { key: 'plTeacherPostPublishStatusCode', label: '发布状态' },
    ],
    columns: [
      { key: 'plTeacherName', label: '老师', statusYes: false },
      { key: 'plTeacherPostText', label: '文案', statusYes: false },
      { key: 'plTeacherPostMediaTypeCode', label: '媒体类型', statusYes: false },
      { key: 'plTeacherPostPublishStatusCode', label: '已发布', statusYes: true },
      { key: 'createTime', label: '创建时间', statusYes: false },
    ],
  },
}

const CUSTOM_HANDWRITTEN_PAGES = new Set([
  'ability/sys/org/index',
  'ability/sys/user/index',
  'customer/customer/index',
  'ability/verification/cmRecord/index',
  'ability/im/imMessageCenter/index',
])

const leaves = walkMenus(menuTree.systems[0].menus)
const configs = leaves.map((menu) => {
  const perUrl = menu.perUrl
  const legacy = extractFromLegacy(toLegacyPerUrl(perUrl))
  const staticPages = {
    'workstation/index': '工作台属于业务域能力，请在独立业务项目中承载面向运营/红娘/企业的日常工作台。',
    'log/index': '系统日志页待接入日志查询 API。',
    'dating/systemTest/index': '婚恋系统测试页，待迁移调试表单。',
    'dating/memberConfig/index': '会员配置页，待迁移配置表单。',
    'ability/distribution/systemTest/index': '分销业绩测试页，待迁移。',
  }

  const queryFields = enrichQueryLabels(legacy.queryFields || [], perUrl)
  const columns = legacy.columns?.length
    ? legacy.columns.map(c => ({ ...c, statusYes: /StatusCode$/.test(c.key) && !c.dictCode }))
    : []

  return {
    perUrl,
    perName: menu.perName,
    uniPath: `pages/manage/${perUrl}`,
    dataListUrl: legacy.dataListUrl,
    deleteUrl: legacy.deleteUrl,
    primaryKey: legacy.primaryKey || 'id',
    queryFields,
    columns,
    complex: !!legacy.complex,
    staticContent: staticPages[perUrl] || null,
    emptyHint: !legacy.dataListUrl && !staticPages[perUrl] ? `${menu.perName}：非标准列表页，请参考 _legacy 补全。` : null,
    showAdd: !['ability/monitor/user/index', 'ability/sys/userCancellation/index'].includes(perUrl),
    ...(PAGE_OVERRIDES[perUrl] || {}),
  }
})

const configTs = `/* eslint-disable */\n/** 由 scripts/generate-manage-pages.mjs 自动生成，勿手改 */\n\nexport interface ManageFieldConfig {\n  key: string\n  label: string\n  dictCode?: string\n  defaultValue?: string | null\n}\n\nexport interface ManageColumnConfig {\n  key: string\n  label: string\n  dictCode?: string\n  statusYes?: boolean\n}\n\nexport interface ManagePageConfig {\n  perUrl: string\n  perName: string\n  uniPath: string\n  dataListUrl?: string | null\n  deleteUrl?: string | null\n  addUrl?: string | null\n  editUrl?: string | null\n  primaryKey?: string\n  queryFields?: ManageFieldConfig[]\n  columns?: ManageColumnConfig[]\n  formFields?: ManageFieldConfig[]\n  complex?: boolean\n  staticContent?: string | null\n  emptyHint?: string | null\n  subtitle?: string\n  showAdd?: boolean\n}\n\nexport const MANAGE_PAGE_CONFIGS: Record<string, ManagePageConfig> = ${JSON.stringify(
  Object.fromEntries(configs.map(c => [c.perUrl, c])),
  null,
  2,
)}\n\nexport function getManagePageConfig(perUrl: string) {\n  return MANAGE_PAGE_CONFIGS[perUrl]\n}\n\nexport const MANAGE_MENU_LEAVES = ${JSON.stringify(
  configs.map(({ perUrl, perName, uniPath }) => ({ perUrl, perName, uniPath })),
  null,
  2,
)} as const\n`

fs.writeFileSync(path.join(manageDir, 'constants/manage-pages.ts'), configTs)

for (const cfg of configs) {
  if (CUSTOM_HANDWRITTEN_PAGES.has(cfg.perUrl))
    continue
  const pageDir = path.join(manageDir, path.dirname(cfg.perUrl))
  const pageFile = path.join(pageDir, 'index.vue')
  if (fs.existsSync(pageFile))
    continue
  fs.mkdirSync(pageDir, { recursive: true })
  const vue = `<script lang="ts" setup>
import MgCrudPage from '@manage/components/MgCrudPage.vue'
import { getManagePageConfig } from '@manage/constants/manage-pages'

definePage({
  style: {
    navigationStyle: 'custom',
    navigationBarTitleText: '${cfg.perName}',
  },
})

const config = getManagePageConfig('${cfg.perUrl}')!
</script>

<template>
  <MgCrudPage :config="config" />
</template>
`
  fs.writeFileSync(pageFile, vue)
}

console.log(`Generated ${configs.length} manage pages`)
