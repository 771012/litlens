import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import { buildSite } from './seo/build.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const frontendDir = resolve(here, '..')

const { urls } = buildSite({
  contentDir: resolve(frontendDir, 'content'),
  outDir: resolve(frontendDir, 'dist'),
})

console.log(`[seo] 已生成 ${urls.length} 个公开页 URL`)
