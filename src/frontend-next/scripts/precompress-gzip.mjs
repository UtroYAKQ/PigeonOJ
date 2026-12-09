/**
 * 构建期预压缩：为 dist 中的文本资源生成同名 .gz 文件。
 *
 * 运行时 nginx 开启 gzip_static 后可直接下发预压缩结果，省掉 2 核小机上的实时压缩 CPU，
 * 也避免大 chunk 反复被动态 gzip（前端 assets 里有数百 KB 的 vendor/编辑器 chunk）。
 * 只生成 .gz：官方 nginx 镜像内置 gzip_static，但不含 brotli 模块，生成 .br 无处消费。
 */
import { promises as fs } from 'node:fs'
import path from 'node:path'
import { gzipSync } from 'node:zlib'

const DIST_DIR = path.resolve('dist')
const COMPRESSIBLE = new Set([
  '.js',
  '.mjs',
  '.css',
  '.html',
  '.svg',
  '.json',
  '.txt',
  '.xml',
  '.wasm',
])
// 过小的文件压缩后几乎没有收益，反而多占磁盘与一次 stat
const MIN_BYTES = 1024

async function collect(dir) {
  const entries = await fs.readdir(dir, { withFileTypes: true })
  const files = []
  for (const entry of entries) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) files.push(...(await collect(full)))
    else if (entry.isFile()) files.push(full)
  }
  return files
}

async function main() {
  const hasDist = await fs.stat(DIST_DIR).then(() => true).catch(() => false)
  if (!hasDist) {
    console.error(`[precompress] dist not found: ${DIST_DIR}`)
    process.exitCode = 1
    return
  }

  const files = await collect(DIST_DIR)
  let count = 0
  let rawBytes = 0
  let gzBytes = 0

  for (const file of files) {
    if (file.endsWith('.gz') || file.endsWith('.br')) continue
    if (!COMPRESSIBLE.has(path.extname(file))) continue
    const buffer = await fs.readFile(file)
    if (buffer.length < MIN_BYTES) continue
    const gz = gzipSync(buffer, { level: 9 })
    await fs.writeFile(`${file}.gz`, gz)
    count += 1
    rawBytes += buffer.length
    gzBytes += gz.length
  }

  const ratio = rawBytes ? ((gzBytes / rawBytes) * 100).toFixed(1) : '0.0'
  console.log(
    `[precompress] ${count} files -> .gz, ${(rawBytes / 1024).toFixed(0)}KB -> ${(gzBytes / 1024).toFixed(0)}KB (${ratio}%)`,
  )
}

await main()