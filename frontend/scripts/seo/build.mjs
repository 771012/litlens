import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { marked } from 'marked'
import { SITE_URL, SITE_NAME, SITE_DESCRIPTION } from './site.mjs'
import { renderPage, escapeHtml } from './render.mjs'
import { loadPages, loadPosts } from './content.mjs'
import { renderRobots, renderSitemap, renderNotFound } from './artifacts.mjs'

function write(outDir, relPath, content) {
  const target = join(outDir, relPath)
  mkdirSync(dirname(target), { recursive: true })
  writeFileSync(target, content, 'utf8')
}

function today() {
  return new Date().toISOString().slice(0, 10)
}

function websiteJsonLd() {
  return {
    '@context': 'https://schema.org',
    '@type': 'SoftwareApplication',
    name: SITE_NAME,
    url: SITE_URL,
    description: SITE_DESCRIPTION,
    applicationCategory: 'EducationalApplication',
    operatingSystem: 'Web',
    offers: { '@type': 'Offer', price: '0', priceCurrency: 'CNY' },
  }
}

function articleJsonLd(post) {
  return {
    '@context': 'https://schema.org',
    '@type': 'Article',
    headline: post.title,
    description: post.description,
    datePublished: post.date || today(),
    mainEntityOfPage: `${SITE_URL}/blog/${post.slug}/`,
    author: { '@type': 'Organization', name: SITE_NAME },
    publisher: { '@type': 'Organization', name: SITE_NAME },
  }
}

export function buildSite({ contentDir, outDir }) {
  const pages = loadPages(contentDir)
  const posts = loadPosts(contentDir)
  const urls = []
  const buildDate = today()

  for (const page of Object.values(pages)) {
    const html = renderPage({
      title: page.title,
      description: page.description,
      path: page.path,
      keywords: page.keywords,
      bodyHtml: marked.parse(page.body),
      ogType: 'website',
      jsonLd: page.slug === 'landing' ? websiteJsonLd() : null,
      headScript:
        page.slug === 'landing'
          ? "try{if(localStorage.getItem('auth_access_token')){location.replace('/library')}}catch(e){}"
          : '',
    })
    if (page.slug === 'landing') {
      write(outDir, 'landing.html', html)
    } else {
      write(outDir, join(page.slug, 'index.html'), html)
    }
    urls.push({ path: page.path, lastmod: buildDate })
  }

  const listItems = posts
    .map((post) =>
      [
        '  <li>',
        `    <h2><a href="/blog/${post.slug}/">${escapeHtml(post.title)}</a></h2>`,
        `    <div class="meta">${escapeHtml(post.date || '')}</div>`,
        `    <p>${escapeHtml(post.description)}</p>`,
        '  </li>',
      ].join('\n')
    )
    .join('\n')
  write(
    outDir,
    'blog/index.html',
    renderPage({
      title: '博客 · 论文对比与文献综述方法',
      description: '论文对比、文献综述与论文精读的实操方法，每篇解决一个具体问题。',
      path: '/blog/',
      ogType: 'website',
      bodyHtml: `<ul class="post-list">\n${listItems}\n</ul>`,
    })
  )
  urls.push({ path: '/blog/', lastmod: buildDate })

  for (const post of posts) {
    write(
      outDir,
      join('blog', post.slug, 'index.html'),
      renderPage({
        title: post.title,
        description: post.description,
        path: `/blog/${post.slug}/`,
        keywords: post.keywords,
        bodyHtml: marked.parse(post.body),
        publishedTime: post.date || '',
        jsonLd: articleJsonLd(post),
      })
    )
    urls.push({ path: `/blog/${post.slug}/`, lastmod: post.date || buildDate })
  }

  write(outDir, 'robots.txt', renderRobots())
  write(outDir, 'sitemap.xml', renderSitemap(urls))
  write(outDir, '404.html', renderNotFound())

  return { urls }
}
