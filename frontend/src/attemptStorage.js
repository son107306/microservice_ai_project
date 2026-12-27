const ATTEMPTS_STORAGE_KEY = 'quizgen_attempts_v1'

function readAllAttempts() {
  try {
    const raw = window.localStorage.getItem(ATTEMPTS_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

function writeAllAttempts(data) {
  try {
    window.localStorage.setItem(ATTEMPTS_STORAGE_KEY, JSON.stringify(data))
  } catch {
    // Ignore storage quota or private browsing restrictions.
  }
}

function ownerKey(userId) {
  return userId ? `user:${userId}` : 'guest'
}

export function loadAttemptsForUser(userId) {
  const all = readAllAttempts()
  const bucket = all[ownerKey(userId)]
  return bucket && typeof bucket === 'object' ? bucket : {}
}

export function saveAttemptForUser(userId, quizId, attempt) {
  if (!quizId) return loadAttemptsForUser(userId)
  const all = readAllAttempts()
  const key = ownerKey(userId)
  const current = all[key] && typeof all[key] === 'object' ? all[key] : {}
  const nextBucket = {
    ...current,
    [quizId]: {
      answers: attempt.answers || {},
      flags: Array.isArray(attempt.flags) ? attempt.flags : [],
      score: attempt.score,
      total: attempt.total,
      submittedAt: attempt.submittedAt || new Date().toISOString(),
    },
  }
  all[key] = nextBucket
  writeAllAttempts(all)
  return nextBucket
}

export function deleteAttemptForUser(userId, quizId) {
  if (!quizId) return loadAttemptsForUser(userId)
  const all = readAllAttempts()
  const key = ownerKey(userId)
  const current = all[key] && typeof all[key] === 'object' ? { ...all[key] } : {}
  delete current[quizId]
  all[key] = current
  writeAllAttempts(all)
  return current
}
