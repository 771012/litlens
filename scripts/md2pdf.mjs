#!/usr/bin/env node
/**
 * Markdown -> PDF 转换脚本（Windows 可用）
 *
 * 原理：
 *   1. 用项目自带 marked 把 .md 渲染成排版好的 HTML
 *   2. 用本机 Chrome / Edge 无头模式把 HTML 打印成 PDF
 *   => 所有 Markdown 语法（#、**、`code`、表格、引用、列表…）都会真正渲染
 *
 * 用法：
 *   node scripts/md2pdf.mjs <input.md> [output.pdf]
 *
 * 依赖：
 *   - frontend/node_modules 里的 marked（已随项目安装）
 *   - 系统 Chrome 或 Edge（自动探测，可用 CHROME_PATH 指定）
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..');

function findMarked() {
  const candidates = [
    path.join(REPO, 'frontend', 'node_modules', 'marked'),
    'marked',
  ];
  for (const c of candidates) {
    try {
      return require(c);
    } catch (e) {
      /* try next */
    }
  }
  throw new Error('未找到 marked。请先执行 cd frontend && npm install。');
}

function findChromium() {
  const candidates = [
    process.env.CHROME_PATH,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  ].filter(Boolean);
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  throw new Error('未找到 Chrome / Edge。可设置环境变量 CHROME_PATH 指定浏览器路径。');
}

const TEMPLATE = (body, title) => `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>${title}</title>
<style>
  @page { size: A4; margin: 18mm 16mm; }
  body {
    font-family: "Segoe UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    color: #1a1c24; line-height: 1.65; font-size: 14px; margin: 0;
  }
  h1 { font-size: 26px; border-bottom: 2px solid #d4915e; padding-bottom: 8px; margin-top: 0; }
  h2 { font-size: 20px; border-bottom: 1px solid #e8e6e1; padding-bottom: 4px; margin-top: 28px; }
  h3 { font-size: 16px; margin-top: 22px; }
  h4 { font-size: 14.5px; margin-top: 18px; }
  code {
    background: #f4f2ee; padding: 2px 5px; border-radius: 4px;
    font-family: "Cascadia Code", Consolas, "Courier New", monospace; font-size: 0.92em;
  }
  pre {
    background: #f4f2ee; padding: 12px 14px; border-radius: 6px;
    overflow-x: auto; border: 1px solid #e8e6e1;
  }
  pre code { background: none; padding: 0; }
  blockquote {
    border-left: 4px solid #d4915e; margin: 12px 0; padding: 6px 16px;
    background: #faf9f6; color: #5a5d66;
  }
  table { border-collapse: collapse; width: 100%; margin: 14px 0; }
  th, td { border: 1px solid #e8e6e1; padding: 8px 10px; text-align: left; }
  th { background: #eeece7; font-weight: 600; }
  a { color: #4a6fa5; text-decoration: none; }
  hr { border: none; border-top: 1px solid #e8e6e1; margin: 24px 0; }
  li { margin: 3px 0; }
  img { max-width: 100%; }
</style>
</head>
<body>${body}</body>
</html>`;

function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;',
  }[c]));
}

// ---- main ----
const [, , input, output] = process.argv;
if (!input) {
  console.error('用法: node scripts/md2pdf.mjs <input.md> [output.pdf]');
  process.exit(1);
}

const mdPath = path.resolve(input);
if (!fs.existsSync(mdPath)) {
  console.error('找不到文件: ' + mdPath);
  process.exit(1);
}

const { marked } = findMarked();
const md = fs.readFileSync(mdPath, 'utf8');
const htmlBody = marked.parse(md, { async: false, gfm: true, breaks: false });
const title = escapeHtml(path.basename(mdPath, path.extname(mdPath)));
const html = TEMPLATE(htmlBody, title);

const htmlPath = path.join(process.env.TEMP || '.', `md2pdf-${Date.now()}.html`);
fs.writeFileSync(htmlPath, html, 'utf8');

const outPath = output ? path.resolve(output) : mdPath.replace(/\.md$/i, '.pdf');
const chromium = findChromium();
const fileUrl = pathToFileURL(htmlPath).href;

const args = [
  '--headless=new',
  '--disable-gpu',
  '--no-sandbox',
  '--no-pdf-header-footer',
  `--print-to-pdf=${outPath}`,
  fileUrl,
];
const result = spawnSync(chromium, args, { stdio: 'inherit', timeout: 60000 });

fs.unlinkSync(htmlPath);

if (result.status !== 0) {
  console.error('转换失败，退出码 ' + result.status);
  process.exit(result.status || 1);
}
console.log('PDF 已生成: ' + outPath);