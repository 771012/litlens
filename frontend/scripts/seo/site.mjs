export const SITE_URL = 'https://litlens.cn'
export const SITE_NAME = 'LitLens'
export const SITE_DESCRIPTION = '上传 PDF 论文，自动结构化抽取核心信息，多篇横向对比生成差异表格与分析报告，并支持基于论文的 AI 对话。'

export const NAV = [
  { href: '/features', label: '功能' },
  { href: '/pricing', label: '定价' },
  { href: '/blog/', label: '博客' },
]

// 这些路径交给 SPA 壳，其余未命中的路径一律 404
export const APP_ROUTES = [
  '/login',
  '/library',
  '/extraction',
  '/comparison',
  '/chat',
  '/profile',
  '/payment',
  '/terms',
  '/privacy',
  '/disclaimer',
]
