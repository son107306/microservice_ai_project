import { useEffect, useRef, useState } from 'react'
import { clearAuthToken, uploadDocument, createJob, getJob, getQuiz } from '../services/api'
import { isSavedQuiz } from '../quizUtils'

export const providers = {
  mock: 'Mock · Kiểm thử hệ thống',
  deepseek: 'DeepSeek · V4.1 Flash',
  gemini: 'Gemini · 4 Hydrogen',
  'saved-demo': 'Mở bộ câu hỏi lưu sẵn (JSON)',
}
const attempts = { deepseek: 240, gemini: 240 }
const pollDelay = 1500
const maxBytes = 25 * 1024 * 1024
const defaults = {
  questionCount: 5,
  difficulty: 'progressive',
  provider: 'mock',
  focusTopics: '',
  customPrompt: '',
}
const idle = { phase: 'idle', error: '', jobId: '' }
function isTransientError(err) {
  return err instanceof TypeError || err?.status >= 500
}

function readableError(err) {
  const raw = err instanceof Error ? err.message.trim() : ''
  if (/failed to fetch|networkerror|load failed/i.test(raw))
    return 'Không kết nối được tới máy chủ. Hãy kiểm tra các dịch vụ rồi thử lại.'
  return raw.slice(0, 180) || 'Đã xảy ra lỗi. Vui lòng thử lại.'
}

export default function useGeneration(onReady, { onUnauthorized } = {}) {
  const [options, setOptions] = useState(defaults)
  const [file, setFile] = useState(null)
  const [saved, setSaved] = useState(null)
  const [reading, setReading] = useState(false)
  const [status, setStatus] = useState(idle)
  const [elapsedSec, setElapsedSec] = useState(0)
  const startedAtRef = useRef(0)
  const { provider, questionCount } = options
  const { phase, jobId } = status
  const fromJson = provider === 'saved-demo'
  const busy = reading || !['idle', 'ready', 'failed', 'timeout'].includes(phase)
  useEffect(() => {
    if (!busy || reading) return undefined
    if (!startedAtRef.current) startedAtRef.current = Date.now()
    const tick = () => {
      setElapsedSec(Math.max(0, Math.floor((Date.now() - startedAtRef.current) / 1000)))
    }
    tick()
    const timer = window.setInterval(tick, 1000)
    return () => window.clearInterval(timer)
  }, [busy, reading])
  function change(patch) {
    setOptions((old) => ({ ...old, ...patch }))
    setStatus(idle)
    startedAtRef.current = 0
    setElapsedSec(0)
  }
  function reset() {
    setOptions(defaults)
    setFile(null)
    setSaved(null)
    setStatus(idle)
    startedAtRef.current = 0
    setElapsedSec(0)
  }
  function chooseFile(input) {
    if (busy) return
    setStatus(idle)
    if (input) {
      let error = ''
      if (!/\.(pdf|docx|pptx)$/i.test(input.name)) error = 'Chỉ hỗ trợ PDF, DOCX và PPTX.'
      else if (!input.size) error = 'Tệp rỗng. Hãy chọn tài liệu khác.'
      else if (input.size > maxBytes) error = 'Tài liệu vượt quá giới hạn 25 MB.'
      if (error) {
        setStatus({ ...idle, error })
        return
      }
    }
    setFile(input)
  }
  async function chooseJson(input) {
    if (busy) return
    setSaved(null)
    setStatus(idle)
    if (!input) return
    setReading(true)
    try {
      if (input.size > maxBytes) throw new Error('Tệp JSON vượt quá giới hạn 25 MB.')
      const data = JSON.parse(await input.text())
      if (!isSavedQuiz(data)) throw new Error('Mỗi câu hỏi cần có nội dung, 4 lựa chọn và đáp án A–D.')
      setSaved({ name: input.name, size: input.size, data })
    } catch (err) {
      setStatus({
        ...idle,
        error:
          err instanceof SyntaxError
            ? 'Không đọc được tệp. Hãy chọn tệp Quiz JSON hợp lệ.'
            : readableError(err),
      })
    } finally {
      setReading(false)
    }
  }
  function finish(data, filename, notice = '', durationMs = 0) {
    if (!isSavedQuiz(data)) throw new Error('Bộ câu hỏi trống hoặc không đúng định dạng. Hãy thử lại.')
    setStatus({ ...idle, phase: 'ready', count: data.questions.length, notice, durationMs })
    onReady({ data, filename, notice })
  }
  // Resuming the same job must never upload the document or charge for a new job.
  async function poll(id, signal) {
    let transientErrors = 0
    for (let i = 0; i < (attempts[provider] ?? 120); i++) {
      let result
      try {
        result = await getJob(id, signal)
        transientErrors = 0
      } catch (err) {
        if (signal?.aborted || err?.status === 401) throw err
        const isTransient = isTransientError(err)
        if (isTransient && transientErrors < 4) {
          transientErrors += 1
          await new Promise((resolve) => setTimeout(resolve, pollDelay))
          continue
        }
        if (isTransient) {
          setStatus({
            ...idle,
            phase: 'timeout',
            jobId: id,
            error:
              'Mất kết nối tạm thời khi theo dõi tiến trình. Bấm "Tiếp tục theo dõi" để kiểm tra lại mà không tạo đề mới.',
          })
          return
        }
        throw err
      }
      if (result.status === 'completed') {
        if (!result.quiz_id) throw new Error('Đã xử lý xong nhưng chưa nhận được mã bộ câu hỏi.')
        setStatus({ ...idle, phase: 'fetch', jobId: id })
        const data = await getQuiz(result.quiz_id, signal)
        signal?.throwIfAborted()
        const serverMs = Number(result.total_time_ms) || 0
        const wallMs = startedAtRef.current ? Date.now() - startedAtRef.current : 0
        finish(
          data,
          data.filename || file?.name || 'Tài liệu',
          provider === 'mock' ? 'Chế độ Mock · Câu hỏi kiểm thử, không sinh bằng AI.' : '',
          serverMs > 0 ? serverMs : wallMs,
        )
        return
      }
      if (result.status === 'failed')
        throw new Error(result.error_message || 'Không tạo được câu hỏi từ tài liệu này.')
      if (!['processing', 'queued'].includes(result.status))
        throw new Error('Trạng thái xử lý không hợp lệ.')
      setStatus({ ...idle, phase: result.status, jobId: id })
      await new Promise((resolve) => setTimeout(resolve, pollDelay))
    }
    setStatus({ ...idle, phase: 'timeout', jobId: id })
  }
  async function start(resume = false) {
    if (busy) return
    if (fromJson) {
      if (saved) finish(saved.data, saved.name, 'Bộ câu hỏi mở từ tệp JSON.')
      return
    }
    if (!file || !Number.isInteger(questionCount) || questionCount < 5 || questionCount > 40) {
      setStatus({
        ...idle,
        error: !file ? 'Vui lòng chọn tài liệu.' : 'Số câu phải là số nguyên từ 5 đến 40.',
      })
      return
    }
    let activeJobId = resume ? jobId : ''
    if (!resume || !startedAtRef.current) {
      startedAtRef.current = Date.now()
      setElapsedSec(0)
    }
    try {
      if (resume && activeJobId) {
        setStatus({ ...idle, phase: 'processing', jobId: activeJobId })
        await poll(activeJobId)
        return
      }
      setStatus({ ...idle, phase: 'upload' })
      const doc = await uploadDocument(file)
      if (!doc.document_id) throw new Error('Tải tài liệu lên không thành công.')
      setStatus({ ...idle, phase: 'create' })
      const job = await createJob(doc.document_id, questionCount, options)
      if (!job.job_id) throw new Error('Không tạo được yêu cầu xử lý.')
      activeJobId = job.job_id
      setStatus({ ...idle, phase: 'queued', jobId: activeJobId })
      await poll(activeJobId)
    } catch (err) {
      if (err?.status === 401) {
        clearAuthToken()
        onUnauthorized?.()
        setStatus({
          ...idle,
          phase: 'failed',
          error: 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.',
        })
        return
      }
      if (activeJobId && isTransientError(err)) {
        setStatus({
          ...idle,
          phase: 'timeout',
          jobId: activeJobId,
          error:
            'Kết nối máy chủ bị gián đoạn. Bấm "Tiếp tục theo dõi" để lấy kết quả mà không tạo đề mới.',
        })
        return
      }
      setStatus({ ...idle, phase: 'failed', error: readableError(err) })
    }
  }
  return {
    options,
    change,
    reset,
    file,
    chooseFile,
    saved,
    chooseJson,
    status,
    elapsedSec,
    busy,
    reading,
    fromJson,
    start,
  }
}
