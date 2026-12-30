/** Retain intentional ideographic spaces at the start of Markdown text. */
export function trimMarkdownSource(source: string): string {
  return source.trimEnd().replace(/^[^\S\u3000]+/, '')
}
