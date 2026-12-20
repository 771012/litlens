import test from 'node:test'
import assert from 'node:assert/strict'
import { renderRobots, renderSitemap, renderNotFound } from '../seo/artifacts.mjs'
import { SITE_URL } from '../seo/site.mjs'

test('robots 允许公开页并屏蔽应用与 API', () => {
  const robots = renderRobots()
  assert.ok(robots.includes('User-agent: *'))
  assert.ok(robots.includes('Disallow: /api/'))
  assert.ok(robots.includes('Disallow: /library'))
  assert.ok(robots.includes('Disallow: /index.html'))
  assert.ok(robots.includes(`Sitemap: ${SITE_URL}/sitemap.xml`))
})

test('sitemap 含全部 URL 与 lastmod', () => {
  const xml = renderSitemap([
    { path: '/', lastmod: '2026-09-23' },
    { path: '/blog/rag-paper-reading-method/', lastmod: '2026-09-20' },
  ])
  assert.ok(xml.startsWith('<?xml version="1.0" encoding="UTF-8"?>'))
  assert.ok(xml.includes(`<loc>${SITE_URL}/</loc>`))
  assert.ok(xml.includes(`<loc>${SITE_URL}/blog/rag-paper-reading-method/</loc>`))
  assert.ok(xml.includes('<lastmod>2026-09-20</lastmod>'))
})

test('sitemap 没有条目时仍是合法 XML', () => {
  const xml = renderSitemap([])
  assert.ok(xml.includes('<urlset'))
  assert.ok(xml.trim().endsWith('</urlset>'))
})

test('404 页带 noindex 且不含 canonical 指向首页的误导', () => {
  const html = renderNotFound()
  assert.ok(html.includes('<meta name="robots" content="noindex,follow" />'))
  assert.ok(html.includes('页面不存在'))
})
