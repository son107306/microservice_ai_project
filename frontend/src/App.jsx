
import { useEffect, useRef, useState } from 'react'
import {
  uploadDocument,
  createJob,
  getJob,
  getQuiz,
} from './services/api'
import './App.css'

// Cac cau hinh chung
const MAX_FILE_SIZE = 10 * 1024 * 1024
const ALLOWED_TYPES = ['pdf', 'docx', 'pptx']
const LETTERS = ['A', 'B', 'C', 'D']
const DEFAULT_DIFFICULTY = 'progressive'
const DEFAULT_PROVIDER = 'mock'
const DEMO_OPEN_DELAY_MS = 2000
const GEMINI_DEMO_WAIT_SECONDS = 20
const PROVIDER_LABELS = {
  mock: 'Mock LLM',
  gemini: 'Gemini',
  'saved-demo': 'Quiz lưu sẵn',
}

// Ham cho bat dong bo
function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

// Dinh dang kich thuoc file
function formatBytes(bytes) {
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }

  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function isQuizText(value) {
  return typeof value === 'string' && value.trim().length > 0
}

function isSavedQuiz(data) {
  return (
    Array.isArray(data?.questions) &&
    data.questions.length > 0 &&
    (data.quiz_id == null || typeof data.quiz_id === 'string') &&
    (data.topic_summary == null || typeof data.topic_summary === 'string') &&
    data.questions.every((question) => (
      isQuizText(question?.question) &&
      Array.isArray(question.options) &&
      question.options.length === LETTERS.length &&
      question.options.every(isQuizText) &&
      LETTERS.includes(question.correct_answer) &&
      (question.explanation == null || typeof question.explanation === 'string')
    ))
  )
}

function App() {
  // 1. State cua tai lieu
  const [file, setFile] = useState(null)
  const [dragging, setDragging] = useState(false)
  const fileInputRef = useRef(null)

  // 2. State cau hinh tao Quiz
  const [questionCount, setQuestionCount] = useState(5)
  const [provider, setProvider] = useState(DEFAULT_PROVIDER)
  const [difficulty, setDifficulty] = useState(DEFAULT_DIFFICULTY)
  const [focusTopics, setFocusTopics] = useState('')
  const [customPrompt, setCustomPrompt] = useState('')
  const [demoQuiz, setDemoQuiz] = useState(null)
  const [demoFileError, setDemoFileError] = useState('')
  const [readingDemoQuiz, setReadingDemoQuiz] = useState(false)
  const demoFileInputRef = useRef(null)

  // 3. State xu ly API
  const [loading, setLoading] = useState(false)
  const [phase, setPhase] = useState('idle')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  // 4. Luu ID cua Document, Job va ket qua Quiz
  const [documentId, setDocumentId] = useState('')
  const [jobId, setJobId] = useState('')
  const [quiz, setQuiz] = useState(null)
  const quizSectionRef = useRef(null)

  // 5. State lam bai trac nghiem
  const [answers, setAnswers] = useState({})
  const [submitted, setSubmitted] = useState(false)
  const [unansweredIndex, setUnansweredIndex] = useState(null)

  const isGemini = provider === 'gemini'
  const isSavedDemo = provider === 'saved-demo'

  useEffect(() => {
    if (phase === 'saved') {
      quizSectionRef.current?.scrollIntoView({ block: 'start' })
    }
  }, [phase])

  // ===== HAM 1: CHON VA KIEM TRA FILE =====
  function handleFile(selectedFile) {
    if (loading || !selectedFile) return

    const extension = selectedFile.name
      .split('.')
      .pop()
      .toLowerCase()

    if (!ALLOWED_TYPES.includes(extension)) {
      setError('Chỉ hỗ trợ file PDF, DOCX hoặc PPTX.')
      return
    }

    if (selectedFile.size === 0) {
      setError('Tài liệu đang rỗng.')
      return
    }

    if (selectedFile.size > MAX_FILE_SIZE) {
      setError('Dung lượng file không được vượt quá 10 MB.')
      return
    }

    setFile(selectedFile)
    setError('')
    setMessage('')
    setPhase('idle')

    // Xoa ket qua cu khi chon tai lieu moi
    setDocumentId('')
    setJobId('')
    setQuiz(null)
    resetQuizAnswers()
  }

  // ===== HAM 2: XU LY KEO THA FILE =====
  function handleDrop(event) {
    event.preventDefault()
    setDragging(false)

    if (loading) return

    const droppedFile = event.dataTransfer.files?.[0]
    handleFile(droppedFile)
  }

  function clearDemoQuiz() {
    setDemoQuiz(null)
    setDemoFileError('')

    if (demoFileInputRef.current) {
      demoFileInputRef.current.value = ''
    }
  }

  async function handleDemoFile(event) {
    const selectedFile = event.target.files?.[0]
    if (!selectedFile) return

    setDemoQuiz(null)
    setDemoFileError('')
    setReadingDemoQuiz(true)

    try {
      const data = JSON.parse(await selectedFile.text())
      if (!isSavedQuiz(data)) {
        setDemoFileError('Quiz cần ít nhất một câu. Mỗi câu cần nội dung, 4 lựa chọn và đáp án đúng từ A đến D.')
        return
      }

      setDemoQuiz({ name: selectedFile.name, data })
    } catch {
      setDemoFileError('Không đọc được tệp. Hãy chọn tệp Quiz JSON hợp lệ.')
    } finally {
      setReadingDemoQuiz(false)
    }
  }

  function showSavedQuiz(statusMessage) {
    setQuiz(demoQuiz.data)
    setPhase('saved')
    setMessage(statusMessage)
  }

  // ===== HAM 3: TAO QUIZ =====
  async function handleGenerate(event) {
    event.preventDefault()

    if (loading || readingDemoQuiz) return

    if (isSavedDemo && !demoQuiz) {
      setError('Vui lòng chọn tệp Quiz JSON trước.')
      return
    }

    if (!isSavedDemo && !file) {
      setError('Vui lòng chọn tài liệu trước.')
      return
    }

    if (!isSavedDemo && (questionCount < 5 || questionCount > 40)) {
      setError('Số câu hỏi phải nằm trong khoảng 5–40.')
      return
    }

    setLoading(true)
    setError('')
    setQuiz(null)
    resetQuizAnswers()
    setDocumentId('')
    setJobId('')

    const signal = isGemini && demoQuiz
      ? AbortSignal.timeout(GEMINI_DEMO_WAIT_SECONDS * 1000)
      : undefined

    try {
      if (isSavedDemo) {
        setPhase('opening-saved')
        setMessage('Đang mở Quiz lưu sẵn...')
        await sleep(DEMO_OPEN_DELAY_MS)
        showSavedQuiz('Đã mở Quiz lưu sẵn.')
        return
      }

      // BUOC 1: Upload len Core Service
      setPhase('upload')
      setMessage('Đang tải tài liệu lên Core Service...')

      const document = await uploadDocument(file, signal)

      if (!document.document_id) {
        throw new Error('Core Service không trả về document_id.')
      }

      setDocumentId(document.document_id)

      // BUOC 2: Tao Job tai Job Service
      setPhase('create')
      setMessage('Đang tạo yêu cầu sinh câu hỏi...')

      const job = await createJob(document.document_id, questionCount, {
        difficulty,
        focusTopics,
        customPrompt,
        provider,
        signal,
      })

      if (!job.job_id) {
        throw new Error('Job Service không trả về job_id.')
      }

      setJobId(job.job_id)
      setPhase('queued')
      setMessage('Job đã vào hàng đợi xử lý.')

      // BUOC 3: Polling trang thai Job
      let quizId = null

      for (let attempt = 0; attempt < 120; attempt++) {
        const result = await getJob(job.job_id, signal)

        if (result.status === 'completed') {
          if (!result.quiz_id) {
            throw new Error(
              'Job đã hoàn thành nhưng chưa có quiz_id.'
            )
          }

          quizId = result.quiz_id
          break
        }

        if (result.status === 'failed') {
          throw new Error(
            result.error_message || 'Worker xử lý thất bại.'
          )
        }

        if (result.status === 'processing') {
          setPhase('processing')
          setMessage('Worker đang xử lý tài liệu...')
        } else if (result.status === 'queued') {
          setPhase('queued')
          setMessage('Job đang chờ Worker tiếp nhận...')
        } else {
          throw new Error(
            `Trạng thái Job không hợp lệ: ${result.status}`
          )
        }

        await sleep(1500)
      }

      if (!quizId) {
        throw new Error(
          'Hết thời gian theo dõi. Job có thể vẫn đang xử lý.'
        )
      }

      // BUOC 4: Lay ket qua tu Core Service
      setPhase('fetch')
      setMessage('Đang tải bộ câu hỏi...')

      const quizData = await getQuiz(quizId, signal)
      signal?.throwIfAborted()

      if (!Array.isArray(quizData.questions)) {
        throw new Error('Dữ liệu Quiz không hợp lệ.')
      }

      setQuiz(quizData)
      setPhase('complete')
      setMessage('Đã tạo bộ câu hỏi thành công!')
    } catch (err) {
      if (signal) {
        showSavedQuiz(signal.aborted
          ? `Gemini chưa trả kết quả sau ${GEMINI_DEMO_WAIT_SECONDS} giây. Đã mở Quiz lưu sẵn.`
          : 'Không lấy được kết quả Gemini. Đã mở Quiz lưu sẵn.')
        return
      }

      setPhase('error')
      setError(
        err instanceof Error
          ? err.message
          : 'Đã xảy ra lỗi không xác định.'
      )
      setMessage('')
    } finally {
      setLoading(false)
    }
  }

  // ===== HAM 4: CHON DAP AN =====
  function handleAnswerSelect(questionIndex, letter) {
    if (submitted) return

    setAnswers((previous) => ({
      ...previous,
      [questionIndex]: letter,
    }))

    if (questionIndex === unansweredIndex) {
      setUnansweredIndex(null)
    }
  }

  function goToQuestion(index) {
    const question = document.getElementById(`quiz-question-${index + 1}`)
    if (!question) return

    question.focus({ preventScroll: true })
    question.scrollIntoView({ block: 'start' })
  }

  // ===== HAM 5: CHAM DIEM =====
  function handleSubmitQuiz() {
    if (!quiz || submitted) return

    const firstUnanswered = quiz.questions.findIndex((_, index) => !answers[index])
    if (firstUnanswered !== -1) {
      setUnansweredIndex(firstUnanswered)
      goToQuestion(firstUnanswered)
      return
    }

    setSubmitted(true)
  }

  function resetQuizAnswers() {
    setAnswers({})
    setSubmitted(false)
    setUnansweredIndex(null)
  }

  // ===== HAM 7: DAT LAI TOAN BO GIAO DIEN =====
  function handleReset() {
    if (loading || readingDemoQuiz) return

    setFile(null)
    setQuestionCount(5)
    setProvider(DEFAULT_PROVIDER)
    setDifficulty(DEFAULT_DIFFICULTY)
    setFocusTopics('')
    setCustomPrompt('')
    setDragging(false)
    setPhase('idle')
    setMessage('')
    setError('')
    setDocumentId('')
    setJobId('')
    setQuiz(null)
    resetQuizAnswers()
    clearDemoQuiz()

    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  // ===== CAC GIA TRI TINH TOAN =====
  const totalQuestions = quiz?.questions?.length || 0
  const answeredCount = Object.keys(answers).length
  const providerLabel = PROVIDER_LABELS[provider]

  const score = quiz
    ? quiz.questions.reduce((total, question, index) => {
        return total + (
          answers[index] === question.correct_answer ? 1 : 0
        )
      }, 0)
    : 0

  const steps = [
    {
      name: 'Tải tài liệu',
      done: Boolean(documentId),
      active: phase === 'upload',
    },
    {
      name: 'Tạo Job',
      done: Boolean(jobId),
      active: phase === 'create',
    },
    {
      name: 'Worker xử lý',
      done: phase === 'complete',
      active: ['queued', 'processing', 'fetch'].includes(phase),
      stopped: phase === 'saved' && Boolean(jobId),
    },
    {
      name: phase === 'saved' ? 'Mở Quiz lưu sẵn' : 'Hoàn thành',
      done: Boolean(quiz),
      active: phase === 'complete',
    },
  ]

  return (
    <div className="app-shell">
      {/* THANH BEN TRAI */}
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">✦</div>

          <div>
            <h2>QuizAI</h2>
            <span>PROJECT 1</span>
          </div>
        </div>

        <div className="sidebar-label">WORKSPACE</div>

        <nav className="sidebar-nav">
          <a href="#workspace" className="nav-link active">
            <span>▦</span>
            Tạo bộ câu hỏi
          </a>

          <a href="#quiz-section" className="nav-link">
            <span>▤</span>
            Kết quả Quiz
          </a>
        </nav>

        <div className="sidebar-bottom">
          <div className="system-card">
            <div className="system-heading">
              <span className="status-dot" />
              Chế độ đang chọn
            </div>

            <p>
              {isSavedDemo
                ? 'Mở bộ câu hỏi từ tệp trên máy.'
                : 'Kết nối Core Service, Job Service và Celery Worker.'}
            </p>

            <span className="system-tag">{providerLabel}</span>
          </div>

          <div className="sidebar-footer">
            HUST · Microservices Project
          </div>
        </div>
      </aside>

      {/* NOI DUNG CHINH */}
      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumb">
            Workspace <span>/</span> Tạo câu hỏi
          </div>

          <div className="topbar-badge">
            <span className="status-dot" />
            React + FastAPI
          </div>
        </header>

        {/* HERO */}
        <section className="hero">
          <div className="hero-content">
            <div className="hero-eyebrow">
              AI-POWERED LEARNING
            </div>

            <h1>
              Biến tài liệu thành
              <br />
              <span>bộ câu hỏi thông minh.</span>
            </h1>

            <p>
              Tải tài liệu học tập, tạo câu hỏi trắc nghiệm,
              làm bài và kiểm tra kiến thức trong một nơi.
            </p>

            <div className="hero-tags">
              <span>PDF</span>
              <span>DOCX</span>
              <span>PPTX</span>
              <span>5–40 câu</span>
            </div>
          </div>

          <div className="hero-decoration" aria-hidden="true">
            <div className="orbit orbit-one" />
            <div className="orbit orbit-two" />
            <div className="hero-symbol">✦</div>
          </div>
        </section>

        <div className="section-heading" id="workspace">
          <div>
            <p className="section-eyebrow">GET STARTED</p>
            <h2>Tạo bộ câu hỏi mới</h2>
            <p>
              Hoàn thành các thiết lập bên dưới để bắt đầu.
            </p>
          </div>

          <span className="section-count">01 / 02</span>
        </div>

        <div className="workspace-grid">
          {/* COT TRAI: FORM */}
          <section className="panel">
            <div className="panel-heading">
              <div className="panel-icon">01</div>

              <div>
                <h3>Tài liệu đầu vào</h3>
                <p>Chọn tài liệu cần tạo câu hỏi</p>
              </div>
            </div>

            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.pptx"
              className="visually-hidden"
              disabled={loading}
              onChange={(event) => {
                handleFile(event.target.files?.[0])
              }}
            />

            <div
              className={`dropzone ${dragging ? 'dragging' : ''}`}
              role="button"
              tabIndex={loading ? -1 : 0}
              aria-label="Chọn hoặc kéo thả tài liệu"
              onClick={() => {
                if (!loading) fileInputRef.current?.click()
              }}
              onKeyDown={(event) => {
                if (
                  !loading &&
                  (event.key === 'Enter' || event.key === ' ')
                ) {
                  event.preventDefault()
                  fileInputRef.current?.click()
                }
              }}
              onDragOver={(event) => {
                event.preventDefault()
                if (!loading) setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={handleDrop}
            >
              <div className="upload-icon">⇧</div>

              <h4>Kéo thả tài liệu vào đây</h4>

              <p>
                Hoặc <strong>nhấn để chọn từ máy tính</strong>
              </p>

              <span>PDF, DOCX, PPTX · Tối đa 10 MB</span>
            </div>

            {file && (
              <div className="selected-file">
                <div className="file-icon">
                  {file.name.split('.').pop().toUpperCase()}
                </div>

                <div className="file-info">
                  <strong title={file.name}>{file.name}</strong>
                  <span>{formatBytes(file.size)}</span>
                </div>

                <span className="file-check">✓</span>
              </div>
            )}

            <div className="form-divider" />

            <div className="panel-heading settings-heading">
              <div className="panel-icon">02</div>

              <div>
                <h3>Cấu hình bộ câu hỏi</h3>
                <p>Điều chỉnh số lượng câu hỏi</p>
              </div>
            </div>

            <div className="setting-title">
              <label htmlFor="question-count">
                Số câu hỏi
              </label>

              <span className="count-badge">
                {questionCount} câu
              </span>
            </div>

            <input
              id="question-count"
              type="range"
              min="5"
              max="40"
              step="1"
              value={questionCount}
              disabled={loading}
              onChange={(event) =>
                setQuestionCount(Number(event.target.value))
              }
              className="question-slider"
            />

            <div className="range-labels">
              <span>5 câu</span>
              <span>40 câu</span>
            </div>

            <div className="presets">
              {[5, 10, 20, 40].map((count) => (
                <button
                  key={count}
                  type="button"
                  disabled={loading}
                  className={
                    questionCount === count
                      ? 'preset active'
                      : 'preset'
                  }
                  onClick={() => setQuestionCount(count)}
                >
                  {count} câu
                </button>
              ))}
            </div>

            <div className="custom-settings">
              <label htmlFor="difficulty">Mức độ câu hỏi</label>
              <select
                id="difficulty"
                value={difficulty}
                disabled={loading}
                onChange={(event) => setDifficulty(event.target.value)}
              >
                <option value="progressive">Tăng dần từ dễ đến khó</option>
                <option value="easy">Dễ</option>
                <option value="medium">Trung bình</option>
                <option value="hard">Khó</option>
              </select>
            </div>

            <div className="custom-settings">
              <label htmlFor="focus-topics">Nội dung muốn tập trung</label>
              <input
                id="focus-topics"
                type="text"
                maxLength={500}
                value={focusTopics}
                disabled={loading}
                aria-describedby="focus-topics-hint"
                placeholder="Ví dụ: Ma trận, định thức..."
                onChange={(event) => setFocusTopics(event.target.value)}
              />
              <p className="setting-hint" id="focus-topics-hint">
                Bỏ trống để bao quát toàn bộ tài liệu.
              </p>
            </div>

            <div className="custom-settings">
              <label htmlFor="custom-prompt">Yêu cầu tùy chỉnh</label>
              <textarea
                id="custom-prompt"
                rows={4}
                maxLength={2000}
                value={customPrompt}
                disabled={loading}
                aria-describedby="custom-prompt-hint"
                placeholder="Ví dụ: Ưu tiên câu hỏi tính toán, đủ dữ kiện và lời giải từng bước."
                onChange={(event) => setCustomPrompt(event.target.value)}
              />
              <p className="setting-hint" id="custom-prompt-hint">
                Không bắt buộc. Để trống sẽ sử dụng prompt mặc định của hệ thống.
              </p>
            </div>

            <div className="custom-settings">
              <label htmlFor="ai-provider">Chế độ tạo Quiz</label>
              <select
                id="ai-provider"
                value={provider}
                disabled={loading || readingDemoQuiz}
                aria-describedby="ai-provider-hint"
                onChange={(event) => setProvider(event.target.value)}
              >
                <option value="mock">Mock – Kiểm thử hệ thống</option>
                <option value="gemini">Gemini – Sinh câu hỏi từ tài liệu</option>
                <option value="saved-demo">Quiz lưu sẵn – Trình diễn</option>
              </select>
            </div>

            <div className="mode-info">
              <span className="mode-icon">✦</span>

              <div>
                <strong>Chế độ {providerLabel}</strong>
                <p id="ai-provider-hint" aria-live="polite">
                  {isSavedDemo
                    ? 'Mở bộ câu hỏi từ tệp JSON, không cần chọn tài liệu hay gọi API.'
                    : isGemini
                      ? 'Gemini sử dụng API của Google và có thể phát sinh chi phí.'
                      : 'Mock tạo câu hỏi giả lập để kiểm thử.'}
                </p>
              </div>
            </div>

            {(isGemini || isSavedDemo) && (
              <div className="custom-settings">
                <label htmlFor="demo-quiz-file">
                  {isSavedDemo ? 'Tệp Quiz JSON' : 'Tệp Quiz dự phòng (tùy chọn)'}
                </label>
                <input
                  ref={demoFileInputRef}
                  id="demo-quiz-file"
                  type="file"
                  accept=".json,application/json"
                  disabled={loading || readingDemoQuiz}
                  aria-describedby="demo-quiz-hint"
                  aria-invalid={Boolean(demoFileError)}
                  onChange={handleDemoFile}
                />
                <p className="setting-hint" id="demo-quiz-hint">
                  {isSavedDemo
                    ? 'Bộ câu hỏi đã chọn sẽ mở sau khoảng 2 giây.'
                    : `Mở bộ dự phòng nếu không lấy được kết quả Gemini hoặc đã chờ khoảng ${GEMINI_DEMO_WAIT_SECONDS} giây. Nội dung bộ dự phòng cố định theo tệp JSON.`}
                </p>
                {readingDemoQuiz && <p className="setting-hint" role="status">Đang đọc tệp Quiz...</p>}
                {demoFileError && <p className="error-message" role="alert">{demoFileError}</p>}
                {demoQuiz && (
                  <div className="demo-file-details">
                    <span className="setting-hint">
                      {demoQuiz.name} · {demoQuiz.data.questions.length} câu
                    </span>
                    <button
                      type="button"
                      className="demo-file-remove"
                      disabled={loading}
                      onClick={clearDemoQuiz}
                    >
                      Bỏ tệp
                    </button>
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleGenerate}>
              <button
                type="submit"
                className="generate-button"
                disabled={loading || readingDemoQuiz || (isSavedDemo ? !demoQuiz : !file)}
              >
                {loading ? (
                  <>
                    <span className="spinner" />
                    {isSavedDemo ? 'Đang mở Quiz...' : 'Đang xử lý...'}
                  </>
                ) : (
                  <>
                    <span>✦</span>
                    {isSavedDemo ? 'Mở bộ câu hỏi' : 'Tạo bộ câu hỏi'}
                    <span>→</span>
                  </>
                )}
              </button>
            </form>

            <button
              type="button"
              className="reset-button"
              onClick={handleReset}
              disabled={loading || readingDemoQuiz}
            >
              Đặt lại biểu mẫu
            </button>
          </section>

          {/* COT PHAI: TRANG THAI */}
          <section className="panel progress-panel">
            <div className="panel-heading">
              <div className="panel-icon">↗</div>

              <div>
                <h3>Tiến trình xử lý</h3>
                <p>{isSavedDemo ? 'Mở bộ câu hỏi để trình diễn' : 'Theo dõi Job theo thời gian thực'}</p>
              </div>
            </div>

            <div className="progress-list" hidden={isSavedDemo && !jobId}>
              {steps.map((step, index) => (
                <div className="progress-item" key={step.name}>
                  <div
                    className={`step-number ${
                      step.done
                        ? 'done'
                        : step.active
                          ? 'current'
                          : ''
                    }`}
                  >
                    {step.done ? '✓' : index + 1}
                  </div>

                  <div className="step-content">
                    <strong>{step.name}</strong>

                    <span>
                      {step.done
                        ? 'Đã hoàn thành'
                        : step.active
                          ? 'Đang thực hiện'
                          : step.stopped
                            ? 'Đã dừng theo dõi'
                            : 'Chưa bắt đầu'}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            <div className="process-status" aria-live="polite">
              <span
                className={`status-dot ${
                  loading ? 'pulsing' : ''
                }`}
              />

              <span>
                {message || (isSavedDemo ? 'Sẵn sàng mở Quiz lưu sẵn' : 'Sẵn sàng nhận tài liệu')}
              </span>
            </div>

            {error && (
              <div className="error-message" role="alert">
                {error}
              </div>
            )}

            {jobId && (
              <div className="job-details">
                <span>JOB ID</span>
                <code>{jobId}</code>
              </div>
            )}

            <div className="progress-note" hidden={isSavedDemo && !jobId}>
              <strong>Lưu ý</strong>
              <p>
                Tiến trình phản ánh trạng thái Job từ backend,
                không phải phần trăm xử lý từng trang.
              </p>
            </div>
          </section>
        </div>

        {/* KET QUA TRAC NGHIEM */}
        <section className="quiz-section" id="quiz-section" ref={quizSectionRef}>
          <div className="section-heading">
            <div>
              <p className="section-eyebrow">YOUR RESULTS</p>
              <h2>Bộ câu hỏi của bạn</h2>
              <p>
                Làm bài, nộp bài và xem giải thích từng câu.
              </p>
            </div>

            <span className="section-count">02 / 02</span>
          </div>

          {!quiz ? (
            <div className="empty-state">
              <div className="empty-symbol">▤</div>

              <h3>Chưa có bộ câu hỏi</h3>

              <p>
                {isSavedDemo
                  ? 'Chọn tệp Quiz JSON và nhấn "Mở bộ câu hỏi" để bắt đầu.'
                  : 'Chọn tài liệu và nhấn "Tạo bộ câu hỏi" để bắt đầu.'}
              </p>
            </div>
          ) : (
            <div className="quiz-content">
              <div className="quiz-summary">
                <div>
                  <span className={`quiz-tag${phase === 'saved' ? ' quiz-tag-saved' : ''}`}>
                    {phase === 'saved' ? 'QUIZ LƯU SẴN' : 'QUIZ ĐÃ SẴN SÀNG'}
                  </span>

                  <h3>
                    Bộ câu hỏi gồm {totalQuestions} câu
                  </h3>

                  {quiz.topic_summary && (
                    <p>{quiz.topic_summary}</p>
                  )}
                </div>
              </div>

              {submitted && (
                <div className="score-card" aria-live="polite">
                  <span>KẾT QUẢ BÀI LÀM</span>

                  <h2>
                    {score}/{totalQuestions}
                  </h2>

                  <p>
                    Bạn trả lời đúng {score} trên {totalQuestions} câu.
                  </p>

                  <button
                    type="button"
                    onClick={resetQuizAnswers}
                  >
                    Làm lại bài này
                  </button>
                </div>
              )}

              <nav className="quiz-navigation" aria-labelledby="quiz-navigation-title">
                <div className="quiz-navigation-header">
                  <h3 id="quiz-navigation-title">Danh sách câu hỏi</h3>
                  <span className="answered-badge">
                    {answeredCount}/{totalQuestions} đã làm
                  </span>
                </div>
                <div className="quiz-navigation-grid">
                  {quiz.questions.map((_, index) => {
                    const answered = Boolean(answers[index])

                    return (
                      <button
                        key={index}
                        type="button"
                        className={`question-link${answered ? ' answered' : ''}`}
                        aria-label={`Câu ${index + 1}, ${answered ? 'đã trả lời' : 'chưa trả lời'}`}
                        onClick={() => goToQuestion(index)}
                      >
                        {index + 1}
                        {answered && <span aria-hidden="true">✓</span>}
                      </button>
                    )
                  })}
                </div>
              </nav>

              <div className="questions-list">
                {quiz.questions.map((question, index) => (
                  <article
                    className="question-card"
                    id={`quiz-question-${index + 1}`}
                    aria-labelledby={`quiz-question-title-${index + 1}`}
                    tabIndex={-1}
                    key={`${quiz.quiz_id}-${index}`}
                  >
                    <div className="question-header">
                      <span>CÂU {index + 1}</span>

                      {submitted && (
                        <span
                          className={
                            answers[index] === question.correct_answer
                              ? 'result-correct'
                              : 'result-wrong'
                          }
                        >
                          {answers[index] === question.correct_answer
                            ? '✓ Chính xác'
                            : '✕ Chưa đúng'}
                        </span>
                      )}
                    </div>

                    {unansweredIndex === index && (
                      <p className="quiz-incomplete-warning" role="alert">
                        Bạn còn {totalQuestions - answeredCount} câu chưa trả lời.
                        Hãy làm câu {index + 1} trước khi nộp bài.
                      </p>
                    )}

                    <h3 id={`quiz-question-title-${index + 1}`}>{question.question}</h3>

                    <div className="options-list">
                      {question.options.map((option, optionIndex) => {
                        const letter = LETTERS[optionIndex]

                        const selected =
                          answers[index] === letter

                        const isCorrect =
                          letter === question.correct_answer

                        let optionClass = 'option-button'

                        if (selected) {
                          optionClass += ' selected'
                        }

                        if (submitted && isCorrect) {
                          optionClass += ' correct'
                        }

                        if (submitted && selected && !isCorrect) {
                          optionClass += ' incorrect'
                        }

                        return (
                          <button
                            key={letter}
                            type="button"
                            className={optionClass}
                            disabled={submitted}
                            aria-pressed={selected}
                            onClick={() =>
                              handleAnswerSelect(index, letter)
                            }
                          >
                            <span className="option-letter">
                              {letter}
                            </span>

                            <span>{option}</span>
                          </button>
                        )
                      })}
                    </div>

                    {submitted && (
                      <div className="explanation">
                        <strong>
                          Đáp án đúng: {question.correct_answer}
                        </strong>

                        <p>
                          {question.explanation ||
                            'Chưa có lời giải chi tiết.'}
                        </p>
                      </div>
                    )}
                  </article>
                ))}
              </div>

              {!submitted && (
                <div className="submit-area">
                  <p>
                    Đã trả lời {answeredCount}/{totalQuestions} câu
                  </p>

                  <button
                    type="button"
                    className="generate-button submit-button"
                    onClick={handleSubmitQuiz}
                  >
                    Nộp bài và chấm điểm
                    <span>→</span>
                  </button>
                </div>
              )}
            </div>
          )}
        </section>

        <footer className="main-footer">
          QuizAI · Project 1 · Hệ thống Microservices
        </footer>
      </main>
    </div>
  )
}

export default App
