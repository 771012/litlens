import test from 'node:test'
import assert from 'node:assert/strict'
import { parseFrontmatter } from '../seo/frontmatter.mjs'

test('解析 key: value 形式的 frontmatter', () => {
  const raw = [
    '---',
    'title: 如何快速对比多篇论文',
    'slug: how-to-compare-multiple-papers',
    'lang: zh',
    '---',
    '',
    '正文第一段。',
  ].join('\n')
  const { data, body } = parseFrontmatter(raw)
  assert.equal(data.title, '如何快速对比多篇论文')
  assert.equal(data.slug, 'how-to-compare-multiple-papers')
  assert.equal(data.lang, 'zh')
  assert.equal(body.trim(), '正文第一段。')
})

test('去掉值两端的引号', () => {
  const { data } = parseFrontmatter('---\ntitle: "带引号"\n---\n正文')
  assert.equal(data.title, '带引号')
})

test('没有 frontmatter 时返回空 data 与全文', () => {
  const { data, body } = parseFrontmatter('# 只有正文\n内容')
  assert.deepEqual(data, {})
  assert.equal(body, '# 只有正文\n内容')
})

test('兼容 CRLF 与 BOM', () => {
  const { data, body } = parseFrontmatter('\uFEFF---\r\ntitle: CRLF\r\n---\r\n正文')
  assert.equal(data.title, 'CRLF')
  assert.equal(body.trim(), '正文')
})
