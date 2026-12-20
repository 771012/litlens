import { SITE_URL, SITE_NAME, NAV } from './site.mjs'

export function escapeHtml(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

const PAGE_CSS = `
  :root { --ink:#1f2328; --muted:#57606a; --line:#d0d7de; --brand:#2f6feb; --bg:#ffffff; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink); line-height:1.75;
    font-family:-apple-system,"Segoe UI","Noto Sans SC","Microsoft YaHei",sans-serif; }
  .wrap { max-width:820px; margin:0 auto; padding:0 20px; }
  header.site { border-bottom:1px solid var(--line); }
  header.site .wrap { display:flex; align-items:center; justify-content:space-between; height:64px; }
  .brand { font-weight:600; font-size:18px; color:var(--ink); text-decoration:none; }
  nav a { margin-left:20px; color:var(--muted); text-decoration:none; font-size:15px; }
  nav a:hover { color:var(--brand); }
  main { padding:48px 0 64px; }
  h1 { font-size:30px; line-height:1.35; margin:0 0 8px; }
  h2 { font-size:21px; margin:36px 0 12px; }
  p, li { font-size:16px; }
  .meta { color:var(--muted); font-size:14px; margin-bottom:32px; }
  a { color:var(--brand); }
  .cta { display:inline-block; margin-top:12px; padding:10px 20px; border-radius:6px;
    background:var(--brand); color:#fff; text-decoration:none; font-weight:500; }
  .card { border:1px solid var(--line); border-radius:8px; padding:20px; margin:16px 0; }
  .post-list { list-style:none; padding:0; }
  .post-list li { border-bottom:1px solid var(--line); padding:20px 0; }
  .post-list h2 { margin:0 0 6px; font-size:19px; }
  footer.site { border-top:1px solid var(--line); color:var(--muted); font-size:14px; }
  footer.site .wrap { padding:24px 20px; display:flex; flex-wrap:wrap; gap:16px; }
  footer.site a { color:var(--muted); }
  pre { background:#f6f8fa; padding:12px; border-radius:6px; overflow:auto; }
  code { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:14px; }
`

export function renderPage({
  title,
  description,
  path,
  bodyHtml,
  keywords = '',
  jsonLd = null,
  ogType = 'article',
  publishedTime = '',
  robots = 'index,follow',
  headScript = '',
}) {
  const canonical = SITE_URL + path
  const head = [
    '<meta charset="UTF-8" />',
    '<meta name="viewport" content="width=device-width, initial-scale=1.0" />',
    `<title>${escapeHtml(title)}</title>`,
    `<meta name="description" content="${escapeHtml(description)}" />`,
    keywords ? `<meta name="keywords" content="${escapeHtml(keywords)}" />` : '',
    `<meta name="robots" content="${robots}" />`,
    '<meta name="baidu-site-verification" content="codeva-rzOIyaUq0O" />',
    `<link rel="canonical" href="${canonical}" />`,
    '<link rel="icon" type="image/svg+xml" href="/favicon.svg" />',
    `<meta property="og:type" content="${ogType}" />`,
    `<meta property="og:site_name" content="${escapeHtml(SITE_NAME)}" />`,
    '<meta property="og:locale" content="zh_CN" />',
    `<meta property="og:title" content="${escapeHtml(title)}" />`,
    `<meta property="og:description" content="${escapeHtml(description)}" />`,
    `<meta property="og:url" content="${canonical}" />`,
    `<meta property="og:image" content="${SITE_URL}/og-image.png" />`,
    '<meta name="twitter:card" content="summary_large_image" />',
    publishedTime ? `<meta property="article:published_time" content="${publishedTime}" />` : '',
    jsonLd ? `<script type="application/ld+json">${JSON.stringify(jsonLd)}</script>` : '',
    headScript ? `<script>${headScript}</script>` : '',
  ].filter(Boolean).join('\n    ')

  const nav = NAV.map((item) => `<a href="${item.href}">${escapeHtml(item.label)}</a>`).join('')

  return `<!DOCTYPE html>
<html lang="zh-CN">
  <head>
    ${head}
    <style>${PAGE_CSS}</style>
  </head>
  <body>
    <header class="site"><div class="wrap">
      <a class="brand" href="/">${escapeHtml(SITE_NAME)}</a>
      <nav>${nav}</nav>
    </div></header>
    <main><div class="wrap">
<h1>${escapeHtml(title)}</h1>
${bodyHtml}
    </div></main>
    <footer class="site"><div class="wrap">
      <a href="/terms">服务条款</a>
      <a href="/privacy">隐私政策</a>
      <a href="/disclaimer">免责声明</a>
    </div></footer>
  </body>
</html>
`
}
