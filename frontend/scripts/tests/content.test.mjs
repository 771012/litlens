import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { mkdtempSync } from 'node:fs'
import { loadPages, loadPosts } from '../seo/content.mjs'

function makeContentDir({ pages = {}, blog = {} } = {}) {
  const root = mkdtempSync(join(tmpdir(), 'litlens-content-'))
  mkdirSync(join(root, 'pages'), { recursive: true })
  mkdirSync(join(root, 'blog'), { recursive: true })
  for (const [name, text] of Object.entries(pages)) writeFileSync(join(root, 'pages', name), text, 'utf8')
  for (const [name, text] of Object.entries(blog)) writeFileSync(join(root, 'blog', name), text, 'utf8')
  return root
}

const LANDING = '---\ntitle: 落地页\ndescription: 描述\nslug: landing\npath: /\nlang: zh\n---\n正文'
const FEATURES = '---\ntitle: 功能\ndescription: 描述\nslug: features\npath: /features\nlang: zh\n---\n正文'
const PRICING = '---\ntitle: 定价\ndescription: 描述\nslug: pricing\npath: /pricing\nlang: zh\n---\n正文'

test('loadPages 返回以 slug 为键的页面', () => {
  const root = makeContentDir({ pages: { 'landing.zh.md': LANDING, 'features.zh.md': FEATURES, 'pricing.zh.md': PRICING } })
  const pages = loadPages(root)
  assert.equal(pages.landing.title, '落地页')
  assert.equal(pages.features.path, '/features')
})

test('缺少必需页面时抛错', () => {
  const root = makeContentDir({ pages: { 'landing.zh.md': LANDING } })
  assert.throws(() => loadPages(root), /features/)
})

test('loadPosts 按日期倒序', () => {
  const a = '---\ntitle: 旧文\ndescription: d\nslug: old-post\ndate: 2026-01-01\nlang: zh\n---\n正文'
  const b = '---\ntitle: 新文\ndescription: d\nslug: new-post\ndate: 2026-09-01\nlang: zh\n---\n正文'
  const root = makeContentDir({ blog: { 'old-post.zh.md': a, 'new-post.zh.md': b } })
  const posts = loadPosts(root)
  assert.deepEqual(posts.map((p) => p.slug), ['new-post', 'old-post'])
})

test('文章缺 slug 时抛错并指出文件名', () => {
  const bad = '---\ntitle: 无 slug\ndescription: d\nlang: zh\n---\n正文'
  const root = makeContentDir({ blog: { 'bad.zh.md': bad } })
  assert.throws(() => loadPosts(root), /bad\.zh\.md/)
})

test('非 zh 文章被过滤掉', () => {
  const en = '---\ntitle: EN\ndescription: d\nslug: en-post\ndate: 2026-01-01\nlang: en\n---\nbody'
  const root = makeContentDir({ blog: { 'en-post.en.md': en } })
  assert.deepEqual(loadPosts(root), [])
})

test('页面 slug 非法时抛错（挡住路径穿越）', () => {
  const bad = '---\ntitle: 坏页\ndescription: d\nslug: ../../../../pwned\npath: /../../../../pwned\nlang: zh\n---\n正文'
  const root = makeContentDir({
    pages: { 'landing.zh.md': LANDING, 'features.zh.md': FEATURES, 'pricing.zh.md': PRICING, 'bad.zh.md': bad },
  })
  assert.throws(() => loadPages(root), /非法 slug/)
})

test('页面 path 与 slug 不一致时抛错', () => {
  const bad = '---\ntitle: 错路径\ndescription: d\nslug: features2\npath: /features-different\nlang: zh\n---\n正文'
  const root = makeContentDir({
    pages: { 'landing.zh.md': LANDING, 'features.zh.md': FEATURES, 'pricing.zh.md': PRICING, 'features2.zh.md': bad },
  })
  assert.throws(() => loadPages(root), /path 与 slug 不一致/)
})

test('非 landing 页面占用根路径时抛错', () => {
  const bad = '---\ntitle: 抢根\ndescription: d\nslug: rogue\npath: /\nlang: zh\n---\n正文'
  const root = makeContentDir({
    pages: { 'landing.zh.md': LANDING, 'features.zh.md': FEATURES, 'pricing.zh.md': PRICING, 'rogue.zh.md': bad },
  })
  assert.throws(() => loadPages(root), /只有 landing/)
})

test('文章 slug 非法时抛错', () => {
  const bad = '---\ntitle: 坏文\ndescription: d\nslug: Bad_Slug\ndate: 2026-01-01\nlang: zh\n---\n正文'
  const root = makeContentDir({ blog: { 'bad.zh.md': bad } })
  assert.throws(() => loadPosts(root), /非法 slug/)
})
