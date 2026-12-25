import type MarkdownIt from 'markdown-it'
import { siteImageUrl } from './image'

type MarkdownRenderer = InstanceType<typeof MarkdownIt>
type RenderRule = NonNullable<MarkdownRenderer['renderer']['rules']['image']>

export const renderToken: RenderRule = (tokens, idx, options, _env, self) =>
  self.renderToken(tokens, idx, options)

/** 站内插图走 960 档缩略图，并延迟解码，避免长题面里的图片阻塞首屏渲染 */
export function applyImageAttrs(token: Parameters<RenderRule>[0][number]): void {
  const src = token.attrGet('src')
  if (src) token.attrSet('src', siteImageUrl(String(src), 960))
  token.attrSet('loading', 'lazy')
  token.attrSet('decoding', 'async')
}

export function installImageRule(renderer: MarkdownRenderer): void {
  const defaultImage = renderer.renderer.rules.image ?? renderToken
  renderer.renderer.rules.image = (tokens, idx, options, env, self) => {
    applyImageAttrs(tokens[idx])
    return defaultImage(tokens, idx, options, env, self)
  }
}
