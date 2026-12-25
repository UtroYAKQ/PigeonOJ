import type { LetterPreview } from '@/api/inbox'

/** Compact, text-only quote summary shared by the draft and sent-message bubble. */
export function letterPreviewText(
  letter: LetterPreview,
  imagePlaceholder: string,
  removedPlaceholder: string,
): string {
  if (letter.content === null) return removedPlaceholder
  const content = letter.content
    .replace(/!\[[^\]]*\]\(attachment:[0-3]\)/g, () => imagePlaceholder)
    .replace(/\s+/g, ' ')
    .trim()
  return content || (letter.image_count ? imagePlaceholder : removedPlaceholder)
}
