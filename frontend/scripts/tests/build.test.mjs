import test from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { buildSite } from '../seo/build.mjs'

function fixture() {
  const contentDir = mkdtempSync(join(tmpdir(), 'litlens-build-content-'))
  mkdirSync(join(contentDir, 'pages'), { recursive: true })
  mkdirSync(join(contentDir, 'blog'), { recursive: true })
  writeFileSync(join(contentDir, 'pages', 'landing.zh.md'),
    '---\ntitle: LitLens · 落地页\ndescription: 落地描述\nkeywords: AI 论文对比工具\nslug: landing\npath: /\nlang: zh\n---\n## 定位\n正文内容', 'utf8')
  writeFileSync(join(contentDir, 'pages', 'features.zh.md'),
    '---\ntitle: 功能\ndescription: 功能描述\nslug: features\npath: /features\nlang: zh\n---\n## 能力', 'utf8')
  writeFileSync(join(contentDir, 'pages', 'pricing.zh.md'),
    '---\ntitle: 定价\ndescription: 定价描述\nslug: pricing\npath: /pricing\nlang: zh\n---\n## 价格', 'utf8')
  writeFileSync(join(contentDir, 'blog', 'rag-paper-reading-method.zh.md'),
    '---\ntitle: RAG 论文精读方法\ndescription: 描述\nslug: rag-paper-reading-method\ndate: 2026-09-20\nlang: zh\n---\n## 方法\n正文', 'utf8')
  return { contentDir, outDir: mkdtempSync(join(tmpdir(), 'litlens-build-out-')) }
}

test('生成落地页、功能页、定价页', () => {
  const { contentDir, outDir } = fixture()
  buildSite({ contentDir, outDir })
  assert.ok(existsSync(join(outDir, 'landing.html')))
  assert.ok(existsSync(join(outDir, 'features', 'index.html')))
  assert.ok(existsSync(join(outDir, 'pricing', 'index.html')))
})

test('生成博客列表与文章页，正文在原始 HTML 里', () => {
  const { contentDir, outDir } = fixture()
  buildSite({ contentDir, outDir })
  const postPath = join(outDir, 'blog', 'rag-paper-reading-method', 'index.html')
  assert.ok(existsSync(join(outDir, 'blog', 'index.html')))
  assert.ok(existsSync(postPath))
  const html = readFileSync(postPath, 'utf8')
  assert.ok(html.includes('RAG 论文精读方法'))
  assert.ok(html.includes('<h2'))
})

test('生成 robots.txt、sitemap.xml、404.html', () => {
  const { contentDir, outDir } = fixture()
  const { urls } = buildSite({ contentDir, outDir })
  assert.ok(existsSync(join(outDir, 'robots.txt')))
  assert.ok(existsSync(join(outDir, 'sitemap.xml')))
  assert.ok(existsSync(join(outDir, '404.html')))
  assert.deepEqual(urls.map((u) => u.path).sort(), [
    '/',
    '/blog/',
    '/blog/rag-paper-reading-method/',
    '/features',
    '/pricing',
  ])
})

test('sitemap 包含博客文章 URL', () => {
  const { contentDir, outDir } = fixture()
  buildSite({ contentDir, outDir })
  const xml = readFileSync(join(outDir, 'sitemap.xml'), 'utf8')
  assert.ok(xml.includes('https://litlens.cn/blog/rag-paper-reading-method/'))
})

test('文章页带 Article 结构化数据与 canonical', () => {
  const { contentDir, outDir } = fixture()
  buildSite({ contentDir, outDir })
  const html = readFileSync(join(outDir, 'blog', 'rag-paper-reading-method', 'index.html'), 'utf8')
  assert.ok(html.includes('"@type":"Article"'))
  assert.ok(html.includes('rel="canonical" href="https://litlens.cn/blog/rag-paper-reading-method/"'))
})

test('每个公开页恰好一个 h1', () => {
  const { contentDir, outDir } = fixture()
  buildSite({ contentDir, outDir })
  const pages = [
    'landing.html',
    'features/index.html',
    'pricing/index.html',
    'blog/index.html',
    'blog/rag-paper-reading-method/index.html',
    '404.html',
  ]
  for (const rel of pages) {
    const html = readFileSync(join(outDir, rel), 'utf8')
    assert.equal((html.match(/<h1>/g) || []).length, 1, rel)
  }
})
