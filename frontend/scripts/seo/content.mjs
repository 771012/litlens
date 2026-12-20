import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { parseFrontmatter } from './frontmatter.mjs'

export function loadMarkdownDir(dir) {
  if (!existsSync(dir)) return []
  return readdirSync(dir)
    .filter((name) => name.endsWith('.md'))
    .sort()
    .map((name) => {
      const raw = readFileSync(join(dir, name), 'utf8')
      const { data, body } = parseFrontmatter(raw)
      return { file: name, ...data, body }
    })
}

const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]*$/

function assertValidSlug(slug, file) {
  if (!SLUG_PATTERN.test(String(slug || ''))) {
    throw new Error(`非法 slug "${slug}"：${file}（只允许小写字母、数字与连字符）`)
  }
}

function assertValidPath(page) {
  if (page.path === '/') {
    if (page.slug !== 'landing') {
      throw new Error(`只有 landing 可以占用根路径：${page.file}`)
    }
    return
  }
  if (page.path !== `/${page.slug}`) {
    throw new Error(`path 与 slug 不一致：${page.file} 的 path 应为 /${page.slug}`)
  }
}

export function loadPages(contentDir) {
  const pages = loadMarkdownDir(join(contentDir, 'pages')).filter(
    (page) => page.lang === 'zh' || !page.lang
  )
  for (const page of pages) {
    assertValidSlug(page.slug, page.file)
    assertValidPath(page)
  }
  const bySlug = Object.fromEntries(pages.map((page) => [page.slug, page]))
  for (const required of ['landing', 'features', 'pricing']) {
    if (!bySlug[required]) {
      throw new Error(`缺少 frontend/content/pages/${required}.zh.md`)
    }
  }
  return bySlug
}

export function loadPosts(contentDir) {
  return loadMarkdownDir(join(contentDir, 'blog'))
    .filter((post) => post.lang === 'zh' || !post.lang)
    .map((post) => {
      for (const field of ['slug', 'title', 'description']) {
        if (!post[field]) throw new Error(`博客文章缺少 ${field}：${post.file}`)
      }
      assertValidSlug(post.slug, post.file)
      return post
    })
    .sort((a, b) => String(b.date || '').localeCompare(String(a.date || '')))
}
