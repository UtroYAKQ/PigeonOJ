#!/usr/bin/env node
/**
 * 滚榜大屏冒烟检查（src/frontend-next/public/scrollboard.html）。
 *
 * 用 jsdom 打开大屏页，逐条触发「下一步」，校验 ICPC 滚榜的两条硬约束：
 *   1. 已结算队伍的名次单调不降（数字只减不增）；
 *   2. 全部揭晓后，页面自算的榜单与数据包的 final_rows 完全一致
 *      （名次 / 通过数 / 罚时 / 每格状态）。
 * 起点也校验一遍：0 步时等于 base_rows 的顺序与通过数。
 *
 * 两路数据源：
 *   · `?mock=1`：页面内置的演示生成器（覆盖多种队伍 / 题量规模）；
 *   · `--fixture=<json>`：后端 `scripts/gen_scrollboard_fixture.py` 用真实
 *     `build_reveal_steps` 生成的数据包——防止后端字段口径漂移时 mock 仍自洽通过。
 *     页面读 fetch，这里用 beforeParse 注入响应。
 *
 * 另外校验非 ACM 数据包被页面明确拒绝（滚榜只支持 ACM）。
 *
 * 页面纯静态、无构建依赖，故这里直接跑 DOM 而不是走 Vitest 组件测试。
 *
 * 用法：node scripts/check-scrollboard.mjs [--fixture=a.json] [--fixture=b.json]
 */
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

import { JSDOM } from 'jsdom'

const here = dirname(fileURLToPath(import.meta.url))
const pagePath = resolve(here, '../public/scrollboard.html')
const html = readFileSync(pagePath, 'utf8')

const fixturePaths = process.argv
  .slice(2)
  .filter((arg) => arg.startsWith('--fixture='))
  .map((arg) => arg.slice('--fixture='.length))

const misses = []
function fail(message) {
  misses.push(message)
}

function readBoard(win) {
  const dbg = win.__sbDebug
  if (!dbg) throw new Error('页面未就绪：__sbDebug 不可用')
  return {
    applied: dbg.applied,
    total: dbg.data.steps.length,
    rows: dbg.rows.map((r) => ({
      uid: r.uid,
      nickname: r.nickname,
      rank: r.rank,
      solved: r.solved,
      total: r.totalPenalty,
      cells: r.cells.map((c) => `${c.accepted ? 'AC' : '-'}${c.attempts}/${c.penalty}`),
    })),
    data: dbg.data,
  }
}

/**
 * 打开页面并等到就绪。`payload` 非空时注入为端点响应（真实夹具）；
 * 否则交给页面自己走 mock 分支。
 */
async function openPage(search, payload) {
  const dom = new JSDOM(html, {
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    url: 'http://localhost/scrollboard.html?' + search,
    beforeParse(win) {
      win.fetch = (url) => {
        if (payload === undefined) {
          throw new Error('mock 模式不应发起网络请求：' + url)
        }
        return Promise.resolve({
          status: 200,
          json: () => Promise.resolve({ code: 0, message: 'ok', data: payload }),
        })
      }
      win.requestAnimationFrame = (cb) => win.setTimeout(() => cb(Date.now()), 0)
      win.cancelAnimationFrame = (id) => win.clearTimeout(id)
      win.HTMLElement.prototype.scrollIntoView = () => {}
    },
  })
  const win = dom.window
  const deadline = Date.now() + 8000
  while (!win.__sbDebug && Date.now() < deadline) {
    // 致命错误分支会替换 body，页面不再提供调试接口
    if (win.document.querySelector('.fatal')) break
    await new Promise((r) => setTimeout(r, 25))
  }
  return dom
}

async function runOne(label, search, payload) {
  const dom = await openPage(search, payload)
  const win = dom.window
  if (!win.__sbDebug) {
    const fatal = win.document.querySelector('.fatal .hint')
    fail(`[${label}] 页面未初始化：${fatal ? fatal.textContent.trim() : '无 __sbDebug'}`)
    dom.window.close()
    return
  }

  const initial = readBoard(win)
  const total = initial.total
  if (initial.applied !== 0) fail(`[${label}] 初始 step 应为 0，实际 ${initial.applied}`)

  // 起点 = base_rows
  const expectedBase = initial.data.base_rows
  if (initial.data.steps.length === 0 && expectedBase.length !== initial.rows.length) {
    fail(`[${label}] 起点队伍数与 base_rows 不一致`)
  }
  for (const row of initial.rows) {
    const base = expectedBase.find((r) => r.user_id === row.uid)
    if (!base) {
      fail(`[${label}] 起点出现 base_rows 之外的队伍 ${row.uid}`)
      continue
    }
    if (base.solved !== row.solved) {
      fail(`[${label}] 起点 ${row.uid} 通过数 ${row.solved} ≠ base_rows ${base.solved}`)
    }
  }
  // 起点顺序与 base_rows（按 rank）一致
  const baseOrder = expectedBase
    .slice()
    .sort((a, b) => a.rank - b.rank)
    .map((r) => r.user_id)
    .filter((uid) => initial.rows.some((r) => r.uid === uid))
  if (baseOrder.length && initial.rows.map((r) => r.uid).join() !== baseOrder.join()) {
    fail(
      `[${label}] 起点顺序与 base_rows 名次不一致\n  页面 ${initial.rows.map((r) => r.uid).join()}\n  期望 ${baseOrder.join()}`,
    )
  }

  // 逐步推进：已结算队伍名次单调不降
  const settledRank = new Map()
  for (let i = 0; i < total; i++) {
    win.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
    await new Promise((r) => setTimeout(r, 0))
    const snap = readBoard(win)
    if (snap.applied !== i + 1) {
      fail(`[${label}] 第 ${i + 1} 步 applied=${snap.applied}`)
      break
    }
    const rankOf = new Map(snap.rows.map((r) => [r.uid, r.rank]))
    const step = snap.data.steps[i]
    if (!step) break
    // 本步所属队伍若已结算（后续无同队步骤），记录其名次
    const nextSameTeam = snap.data.steps.slice(i + 1).some((s) => s.user_id === step.user_id)
    if (!nextSameTeam) {
      const rank = rankOf.get(step.user_id)
      const prev = settledRank.get(step.user_id)
      if (prev != null && rank > prev) {
        fail(`[${label}] 队伍 ${step.user_id} 结算后名次变差：${prev} → ${rank}`)
      }
      settledRank.set(step.user_id, rank)
    }
  }

  // 终局 = final_rows
  const finalSnap = readBoard(win)
  if (finalSnap.applied !== total) fail(`[${label}] 结束时 applied=${finalSnap.applied} ≠ ${total}`)
  const expected = finalSnap.data.final_rows.slice().sort((a, b) => a.rank - b.rank)
  if (expected.length !== finalSnap.rows.length) {
    fail(`[${label}] 终局队伍数 ${finalSnap.rows.length} ≠ final_rows ${expected.length}`)
  }
  for (const exp of expected) {
    const got = finalSnap.rows.find((r) => r.uid === exp.user_id)
    if (!got) {
      fail(`[${label}] 终局缺少队伍 ${exp.user_id}`)
      continue
    }
    if (got.rank !== exp.rank) {
      fail(`[${label}] 终局 ${exp.nickname || exp.user_id} 名次 ${got.rank} ≠ ${exp.rank}`)
    }
    if (got.solved !== exp.solved) {
      fail(`[${label}] 终局 ${exp.nickname || exp.user_id} 通过数 ${got.solved} ≠ ${exp.solved}`)
    }
    if (got.total !== exp.total_penalty) {
      fail(
        `[${label}] 终局 ${exp.nickname || exp.user_id} 罚时 ${got.total} ≠ ${exp.total_penalty}`,
      )
    }
    exp.cells.forEach((cell, idx) => {
      const want = `${cell.accepted ? 'AC' : '-'}${cell.attempts}/${cell.penalty}`
      if (got.cells[idx] !== want) {
        fail(
          `[${label}] 终局 ${exp.nickname || exp.user_id} 第 ${idx} 格 ${got.cells[idx]} ≠ ${want}`,
        )
      }
    })
  }

  console.log(
    `  ✓ ${label}：${initial.rows.length} 队 / ${initial.data.problems.length} 题 / ` +
      `${total} 步（结算 ${settledRank.size} 队）`,
  )
  dom.window.close()
}

/** 非 ACM 数据包必须被页面拒绝（滚榜仅支持 ACM）。 */
async function runRejectsNonAcm() {
  const payload = {
    contest_id: 'x',
    title: 'IOI 赛',
    rule_type: 'IOI',
    board_frozen: true,
    frozen_at: null,
    problems: [],
    base_rows: [],
    final_rows: [],
    steps: [],
  }
  const dom = await openPage('contest_id=x', payload)
  const win = dom.window
  const fatal = win.document.querySelector('.fatal .hint')
  if (!fatal) fail('[非 ACM] 页面没有拒绝 IOI 数据包')
  else if (!/ACM/.test(fatal.textContent)) {
    fail(`[非 ACM] 拒绝理由未提到 ACM：${fatal.textContent.trim()}`)
  } else {
    console.log('  ✓ 非 ACM 数据包被拒绝（滚榜仅支持 ACM）')
  }
  dom.window.close()
}

const cases = [
  ['ACM · 大型赛（24 队 8 题）', 'mock=1&teams=24&problems=8&seed=7'],
  ['ACM · 小型赛（5 队 4 题）', 'mock=1&teams=5&problems=4&seed=11'],
  ['ACM · 12 题上限', 'mock=1&teams=14&problems=12&seed=23'],
  ['ACM · 单队单题', 'mock=1&teams=1&problems=1&seed=3'],
  ['ACM · 空赛（0 队）', 'mock=1&teams=0&problems=3&seed=5'],
]

console.log('rollboard 冒烟检查：')
for (const [label, search] of cases) {
  await runOne(label, search, undefined)
}

for (const path of fixturePaths) {
  const abs = resolve(process.cwd(), path)
  let payload
  try {
    payload = JSON.parse(readFileSync(abs, 'utf8'))
  } catch (error) {
    fail(`[fixture ${path}] 读取失败：${error.message}`)
    continue
  }
  // 夹具可能是完整信封（{code,data}）或裸数据包
  const data = payload && payload.data ? payload.data : payload
  await runOne(`真实夹具 ${path}`, 'contest_id=fixture', data)
}

await runRejectsNonAcm()

if (misses.length) {
  console.error('\n✗ 检查失败：')
  for (const miss of misses) console.error('  - ' + miss)
  process.exit(1)
}
console.log('\n✓ 全部通过')
