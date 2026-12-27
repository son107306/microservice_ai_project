export const LETTERS = ['A', 'B', 'C', 'D']
export function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }

  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function isQuizText(value) {
  return typeof value === 'string' && value.trim().length > 0
}

export function isSavedQuiz(data) {
  return (
    Array.isArray(data?.questions) &&
    data.questions.length > 0 &&
    (data.title == null || typeof data.title === 'string') &&
    (data.quiz_id == null || typeof data.quiz_id === 'string') &&
    (data.topic_summary == null || typeof data.topic_summary === 'string') &&
    data.questions.every(
      (question) =>
        isQuizText(question?.question) &&
        Array.isArray(question.options) &&
        question.options.length === LETTERS.length &&
        question.options.every(isQuizText) &&
        LETTERS.includes(question.correct_answer) &&
        (question.explanation == null || typeof question.explanation === 'string'),
    )
  )
}

export function formatOptionText(option, letter) {
  const pattern = new RegExp(`^\\s*${letter}\\s*[.):-]\\s*`, 'i')
  const cleaned = option.replace(pattern, '').trim()
  return cleaned || option
}
