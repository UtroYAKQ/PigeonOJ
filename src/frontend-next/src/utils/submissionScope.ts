export type SubmissionScope = 'denied' | 'own' | 'all'

/** Only the server can grant access to submission records. */
export function submissionScope(snapshot: { submissions_scope: SubmissionScope }): SubmissionScope {
  const scope = snapshot.submissions_scope
  return scope === 'own' || scope === 'all' ? scope : 'denied'
}
