import { describe, expect, it } from 'vitest'
import { renderMarkdownLite } from './markdown-lite'

import { renderCommentMarkdown, renderMarkdown, renderStatementMarkdown } from './markdown'

describe('utils/markdown（渲染 + 净化）', () => {
  it('轻量渲染保留图片替代文本并延迟加载', () => {
    const html = renderMarkdownLite('![插图](/api/v1/files/x)')
    expect(html).toContain('alt="插图"')
    expect(html).toContain('src="/api/v1/files/x?w=960"')
    expect(html).toContain('loading="lazy"')
    expect(html).toContain('decoding="async"')
  })

  it('题面清洗后保留图片替代文本与缩略图地址', () => {
    const html = renderStatementMarkdown('![插图](/api/v1/files/x)')
    expect(html).toContain('alt="插图"')
    expect(html).toContain('src="/api/v1/files/x?w=960"')
  })

  it('行内公式渲染为 KaTeX', () => {
    const html = renderMarkdown('数据范围为 $1 \\le n \\le 10^9$')
    expect(html).toContain('katex')
  })

  it('块级公式渲染为 KaTeX display', () => {
    const html = renderMarkdown('$$c = \\pm\\sqrt{a^2 + b^2}$$')
    expect(html).toContain('katex-display')
  })

  it('KaTeX 输出的 style / aria-hidden 属性不被剥离', () => {
    const html = renderMarkdown('$x$')
    expect(html).toContain('aria-hidden')
    expect(html).toMatch(/style="/)
  })

  it('原始 HTML 被转义（html:false）', () => {
    const html = renderMarkdown('<b>hi</b>')
    expect(html).not.toContain('<b>')
    expect(html).toContain('&lt;b&gt;')
  })

  it('script 标签被剥离', () => {
    const html = renderMarkdown('hello <script>alert(1)</script>')
    expect(html).not.toContain('<script')
  })

  it('图片与链接属性保留，站内图片走缩略图并延迟加载', () => {
    const html = renderMarkdown('[t](https://a.b) ![p](/api/v1/files/x)')
    expect(html).toContain('href="https://a.b"')
    expect(html).toContain('src="/api/v1/files/x?w=960"')
    expect(html).toContain('loading="lazy"')
    expect(html).toContain('decoding="async"')
  })
})
describe('utils/markdown（题面 HTML 允许列表）', () => {
  it('允许受控 HTML 并保留表格', () => {
    const html = renderStatementMarkdown('<table><tr><td>单元格</td></tr></table>')
    expect(html).toContain('<table>')
    expect(html).toContain('单元格')
  })

  it('剥离危险标签与事件属性', () => {
    const html = renderStatementMarkdown('<p onclick="x">ok</p><script>alert(1)</script><iframe src="x"></iframe>')
    expect(html).toContain('<p>ok</p>')
    expect(html).not.toContain('onclick')
    expect(html).not.toContain('<script')
    expect(html).not.toContain('<iframe')
  })

  it('旧版 KaTeX 下标（无反斜杠命令）也会被重新渲染', () => {
    const legacy = '<span class="katex"><span class="katex-mathml">si s_i</span>'
      + '<span class="katex-html">LEGACY-SUB-BROKEN</span></span>'
    const html = renderStatementMarkdown(legacy)
    expect(html).not.toContain('LEGACY-SUB-BROKEN')
    expect(html).toContain('msupsub')
    expect(html).toContain('<annotation')
  })

  it('旧版 KaTeX 复杂公式会被当前 KaTeX 重新渲染', () => {
    const legacy = String.raw`<span class="katex-display"><span class="katex"><span class="katex-mathml">∑K∣i(ni)\begin{aligned} \sum_{K|i} \binom{n}{i} \end{aligned}</span><span class="katex-html">LEGACY-BROKEN</span></span></span>`
    const html = renderStatementMarkdown(legacy)
    expect(html).not.toContain('LEGACY-BROKEN')
    expect(html).toContain('<annotation')
    expect(html).toContain('mfrac')
  })

  it('正常 Markdown 复杂公式仍由当前 KaTeX 正确渲染', () => {
    const html = renderStatementMarkdown(String.raw`$$\sum_{K|i} \binom{n}{i}$$`)
    expect(html).toContain('mfrac')
  })

  it('四点缩进的 HTML 不应被当作代码块', () => {
    const html = renderStatementMarkdown(
      `<div>first</div>

    <div><h4>输出格式</h4><pre><code>  keep</code></pre></div>`,
    )
    expect(html).toContain('<h4>输出格式</h4>')
    expect(html).not.toContain('&lt;div')
    expect(html).toContain('  keep')
  })

  it('伪造 katex 类的原始 style 也会被剥离', () => {
    const html = renderStatementMarkdown('<span class="katex" style="position:fixed">x</span>')
    expect(html).not.toContain('position:fixed')
  })

  it('非 katex 元素的 style 被剥离，katex 样式保留', () => {
    const html = renderStatementMarkdown(`<div style="position:fixed">x</div>

$x$`)
    expect(html).not.toContain('position:fixed')
    expect(html).toMatch(/katex/)
  })
})
describe('utils/markdown（评论渲染）', () => {
  it('站内图片保留并带评论样式类', () => {
    const html = renderCommentMarkdown('![p](/api/v1/files/2026/11/a.png)')
    expect(html).toContain('src="/api/v1/files/2026/11/a.png?w=960"')
    expect(html).toContain('class="comment-image"')
    expect(html).toContain('loading="lazy"')
  })

  it('外部图片退回 alt 文本，不渲染 img', () => {
    const html = renderCommentMarkdown('![外部图](https://evil.test/a.png)')
    expect(html).not.toContain('<img')
    expect(html).toContain('外部图')
  })

  it('基础 Markdown 渲染与链接加固', () => {
    const html = renderCommentMarkdown('**粗体** [链接](https://a.b)')
    expect(html).toContain('<strong>粗体</strong>')
    expect(html).toContain('target="_blank"')
    expect(html).toContain('rel="noopener noreferrer nofollow"')
  })

  it('脚本不会注入', () => {
    const html = renderCommentMarkdown('<script>alert(1)</script>')
    expect(html).not.toContain('<script')
  })
})

it('私信图片只能由当前消息的附件索引生成，不加载用户提供的 URL',()=>{
 const html=renderCommentMarkdown('**ok** ![image](attachment:0) ![bad](attachment:1) ![private](/api/v1/files/blobs/public/x) ![bad](https://example.com/a.png)',1)
 expect(html).toContain('<strong>ok</strong>')
 expect(html).toContain('data-attachment="0"')
 expect(html).not.toContain('data-attachment="1"')
 expect(html).not.toContain('src=')
})


describe('math rendering regressions', () => {
  for (const render of [renderMarkdown, renderStatementMarkdown]) {
    it('renders a display formula followed by spaces and preserves following text', () => {
      const html = render('$$x^2$$  \n\nAfter')
      expect(html).toContain('katex-display')
      expect(html).not.toContain('katex-error')
      expect(html).toContain('<p>After</p>')
    })
    it('keeps the original inline dollar delimiter protocol', () => {
      for (const source of ['$$x^2$$', '$$ x^2 $$', '$x^2$', '$ x^2 $', 'before $x^2$ after']) {
        const html = render(source)
        expect(html).toContain('<msup>')
        expect(html).not.toContain('katex-error')
      }
      for (const source of ['before$x^2$after', '1$x^2$2', '$20 and $30']) {
        expect(render(source)).not.toContain('class="katex"')
      }
    })
    it('renders valid multiline formulas', () => {
      const html = render('$$\n\\frac{a}{b}\n$$  ')
      expect(html).toContain('<mfrac>')
      expect(html).not.toContain('katex-error')
    })
    it('keeps generated roots, arrows, braces, accents, and cancel lines intact', () => {
      const html = render('$\\sqrt{x}$ and $\\overrightarrow{AB}$ and $\\cancel{x}$ and $\\underbrace{abc}_{n}$ and $\\widehat{abc}$')
      const dom = new DOMParser().parseFromString(html, 'text/html')
      expect(dom.querySelectorAll('.katex')).toHaveLength(5)
      expect(dom.querySelectorAll('.katex-html svg path')).toHaveLength(6)
      expect(dom.querySelector('.katex-html svg line[stroke-width]')).toBeTruthy()
      expect(dom.querySelector('.katex-html svg[viewBox][preserveAspectRatio]')).toBeTruthy()
      expect(dom.querySelector('[data-oj-formula]')).toBeNull()
    })
    it('does not render literal dollar signs, code, or prices as math', () => {
      const html = render('\\$x\\$ and $20 and $30\n\n\x60$x$\x60\n\n\x60\x60\x60bash\n$x$\n\x60\x60\x60')
      expect(html).not.toContain('class="katex"')
      expect(html).toContain('<code>$x$</code>')
    })
  }
  it('rejects raw SVG even when it is beside a generated formula, and keeps trust disabled', () => {
    const html = renderStatementMarkdown('<svg><path d="M123 456"/><foreignObject><iframe src="https://example.com"></iframe></foreignObject></svg>\n\n$\\sqrt{x}$ $\\href{https://example.com}{x}$')
    const dom = new DOMParser().parseFromString(html, 'text/html')
    expect(dom.querySelectorAll('svg')).toHaveLength(1)
    expect(dom.querySelector('.katex-html svg path')).toBeTruthy()
    expect(dom.querySelector('path[d="M123 456"]')).toBeNull()
    expect(dom.querySelector('a,iframe,foreignObject')).toBeNull()
  })
  it('renders math inside HTML text but not in attributes or code', () => {
    const html = renderStatementMarkdown('<div><p title="$a$">Value $x^2$</p><pre>$b$</pre><span class="note">$a_i$</span><script>alert(1)</script><svg><path d="M0 0"/></svg></div>')
    expect(html).toContain('<msup>')
    expect(html).toContain('<msub>')
    expect(html).toContain('title="$a$"')
    expect(html).toContain('<pre>$b$</pre>')
    expect(html).not.toContain('<script')
    expect(html).not.toContain('<svg')
    expect(html).not.toContain('<path')
  })
})
