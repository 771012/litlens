import { SITE_URL } from './site.mjs'
import { renderPage } from './render.mjs'

const DISALLOW = [
  '/api/',
  '/admin.html',
  '/index.html',
  '/login',
  '/library',
  '/extraction',
  '/comparison',
  '/chat',
  '/profile',
  '/payment',
]

export function renderRobots() {
  return [
    'User-agent: *',
    'Allow: /',
    ...DISALLOW.map((path) => `Disallow: ${path}`),
    '',
    `Sitemap: ${SITE_URL}/sitemap.xml`,
    '',
  ].join('\n')
}

export function renderSitemap(entries) {
  const rows = entries
    .map((entry) =>
      [
        '  <url>',
        `    <loc>${SITE_URL}${entry.path}</loc>`,
        entry.lastmod ? `    <lastmod>${entry.lastmod}</lastmod>` : '',
        '  </url>',
      ]
        .filter(Boolean)
        .join('\n')
    )
    .join('\n')
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    rows,
    '</urlset>',
    '',
  ].join('\n')
}

export function renderNotFound() {
  return renderPage({
    title: '页面不存在',
    description: '你访问的页面不存在或已被移除。',
    path: '/404.html',
    robots: 'noindex,follow',
    ogType: 'website',
    bodyHtml: [
      '<p>你访问的页面不存在或已被移除。</p>',
      '<p><a class="cta" href="/">返回首页</a></p>',
    ].join('\n'),
  })
}
