import test from 'node:test'
import assert from 'node:assert/strict'
import { renderPage, escapeHtml } from '../seo/render.mjs'
import { SITE_URL } from '../seo/site.mjs'

const base = {
  title: '如何快速对比多篇论文',
  description: '5 种方法对比多篇论文。',
  path: '/blog/how-to-compare-multiple-papers/',
  bodyHtml: '<h1>正文</h1>',
}

test('canonical 与 og:url 使用站点绝对地址', () => {
  const html = renderPage(base)
  assert.ok(html.includes(`<link rel="canonical" href="${SITE_URL}/blog/how-to-compare-multiple-papers/" />`))
  assert.ok(html.includes(`<meta property="og:url" content="${SITE_URL}/blog/how-to-compare-multiple-papers/" />`))
})

test('description 与 og:image 存在', () => {
  const html = renderPage(base)
  assert.ok(html.includes('<meta name="description" content="5 种方法对比多篇论文。" />'))
  assert.ok(html.includes(`<meta property="og:image" content="${SITE_URL}/og-image.png" />`))
})

test('标题里的尖括号被转义', () => {
  const html = renderPage({ ...base, title: '<script>alert(1)</script>' })
  assert.ok(html.includes('&lt;script&gt;'))
  assert.ok(!html.includes('<title><script>'))
})

test('提供 jsonLd 时输出 ld+json 脚本', () => {
  const html = renderPage({ ...base, jsonLd: { '@type': 'Article', name: 'x' } })
  assert.ok(html.includes('<script type="application/ld+json">'))
  assert.ok(html.includes('"@type":"Article"'))
})

test('未提供 jsonLd 时不输出 ld+json 脚本', () => {
  assert.ok(!renderPage(base).includes('application/ld+json'))
})

test('robots 参数可覆盖默认值', () => {
  const html = renderPage({ ...base, robots: 'noindex,follow' })
  assert.ok(html.includes('<meta name="robots" content="noindex,follow" />'))
})

test('默认 robots 为 index,follow', () => {
  assert.ok(renderPage(base).includes('<meta name="robots" content="index,follow" />'))
})

test('导航链接出现在页面上', () => {
  const html = renderPage(base)
  assert.ok(html.includes('href="/features"'))
  assert.ok(html.includes('href="/blog/"'))
})

test('escapeHtml 转义四个字符', () => {
  assert.equal(escapeHtml('&<>"'), '&amp;&lt;&gt;&quot;')
})

test('headScript 注入到 head 里的内联脚本', () => {
  const html = renderPage({ ...base, headScript: "location.replace('/library')" })
  assert.ok(html.includes("<script>location.replace('/library')</script>"))
})

test('未传 headScript 时页面没有内联脚本', () => {
  assert.ok(!renderPage(base).includes('<script>'))
})

test('页面标题作为 h1 输出', () => {
  const html = renderPage(base)
  assert.ok(html.includes('<h1>如何快速对比多篇论文</h1>'))
})
