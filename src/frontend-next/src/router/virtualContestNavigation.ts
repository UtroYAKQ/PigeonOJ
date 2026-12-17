/** Keep the current public, team, or personal-center contest prefix. */
export function virtualProblemPath(contestPath: string, sid: string, pid: string): string {
  return `${contestPath.replace(/\/$/, '')}/virtual/${encodeURIComponent(sid)}/problems/${encodeURIComponent(pid)}`
}

/** A virtual writing route always ends with /virtual/:virtualId/problems/:problemId. */
export function virtualProblemContestPath(problemPath: string): string {
  return problemPath.replace(/\/virtual\/[^/]+\/problems\/[^/]+\/?$/, '')
}

export function virtualContestViewPath(
  contestPath: string,
  sid: string,
  view: 'problems' | 'submissions',
  record?: string,
): string {
  const query = new URLSearchParams({ virtual: sid, view })
  if (record) query.set('record', record)
  return `${contestPath}?${query}`
}

export function virtualProblemSubmissionPath(problemPath: string, id: string): string {
  return `${problemPath.replace(/\/$/, '')}/submissions/${encodeURIComponent(id)}`
}
