import { useEffect, useState } from 'react'
import {
  ChartNoAxesColumn,
  CircleHelp,
  FilePlus2,
  History,
  LogIn,
  LogOut,
  SquarePen,
} from 'lucide-react'
import {
  clearAuthToken,
  getAuthToken,
  getCurrentUser,
  getQuiz,
  listQuizzes,
} from './services/api'
import {
  deleteAttemptForUser,
  loadAttemptsForUser,
  saveAttemptForUser,
} from './attemptStorage'
import { isSavedQuiz } from './quizUtils'
import { Modal } from './components/Shared'
import AuthModal from './components/AuthModal'
import GeneratePage from './components/GeneratePage'
import HistoryPage from './components/HistoryPage'
import QuizPage from './components/QuizPage'
import useGeneration from './hooks/useGeneration'
import './App.css'
import './interactions.css'

function userInitial(fullName) {
  const words = (fullName || '').trim().split(/\s+/).filter(Boolean)
  if (!words.length) return 'U'
  return words[words.length - 1].charAt(0).toUpperCase()
}

export default function App() {
  const [view, setView] = useState('generate')
  const [submitted, setSubmitted] = useState(false)
  const [session, setSession] = useState(null)
  const [help, setHelp] = useState(false)

  // Tai khoan, lich su de & ket qua da nop
  const [user, setUser] = useState(null)
  const [authModalMode, setAuthModalMode] = useState('')
  const [historyItems, setHistoryItems] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState('')
  const [historyQuery, setHistoryQuery] = useState('')
  const [attemptsByQuizId, setAttemptsByQuizId] = useState(() => loadAttemptsForUser(null))
  const [loadingLastResult, setLoadingLastResult] = useState(false)

  async function refreshHistory(searchTerm = '') {
    if (!getAuthToken()) {
      setHistoryItems([])
      return
    }
    setHistoryLoading(true)
    setHistoryError('')
    try {
      const data = await listQuizzes({ query: searchTerm, limit: 50 })
      setHistoryItems(Array.isArray(data?.items) ? data.items : [])
    } catch (err) {
      if (err?.status === 401) {
        clearAuthToken()
        setUser(null)
        setHistoryItems([])
        setAttemptsByQuizId(loadAttemptsForUser(null))
        return
      }
      setHistoryError(err instanceof Error ? err.message : 'Không tải được lịch sử bộ câu hỏi.')
    } finally {
      setHistoryLoading(false)
    }
  }

  useEffect(() => {
    const token = getAuthToken()
    if (!token) return undefined

    const controller = new AbortController()
    let active = true

    async function restoreSession() {
      try {
        const me = await getCurrentUser(controller.signal)
        if (!active) return
        setUser(me)
        setAttemptsByQuizId(loadAttemptsForUser(me.id))
        const data = await listQuizzes({ limit: 50, signal: controller.signal })
        if (!active) return
        setHistoryItems(Array.isArray(data?.items) ? data.items : [])
      } catch (err) {
        if (!active || controller.signal.aborted) return
        if (err?.status === 401) {
          clearAuthToken()
          setUser(null)
          setHistoryItems([])
          setAttemptsByQuizId(loadAttemptsForUser(null))
        }
      }
    }

    restoreSession()
    return () => {
      active = false
      controller.abort()
    }
  }, [])

  const generation = useGeneration(
    (next) => {
      setSubmitted(false)
      setSession((old) => ({ ...next, initialAttempt: null, id: (old?.id ?? 0) + 1 }))
      if (getAuthToken() && next.data?.quiz_id) {
        refreshHistory(historyQuery)
      }
    },
    {
      onUnauthorized: () => {
        setUser(null)
        setHistoryItems([])
        setHistoryError('')
        setHistoryQuery('')
        setAttemptsByQuizId(loadAttemptsForUser(null))
        setAuthModalMode('login')
      },
    },
  )

  // Tim ket qua gan nhat da luu (de tab Ket qua van bam duoc sau khi F5)
  const latestSavedHistoryItem = user
    ? historyItems
        .filter((item) => Boolean(attemptsByQuizId[item.quiz_id]))
        .sort((a, b) => {
          const ta = attemptsByQuizId[a.quiz_id]?.submittedAt || ''
          const tb = attemptsByQuizId[b.quiz_id]?.submittedAt || ''
          return tb.localeCompare(ta)
        })[0] || null
    : null

  const currentSessionSavedAttempt =
    session?.data?.quiz_id ? attemptsByQuizId[session.data.quiz_id] || null : null

  const canOpenResults =
    !generation.busy &&
    !loadingLastResult &&
    (submitted || Boolean(currentSessionSavedAttempt) || Boolean(latestSavedHistoryItem))

  function navigate(nextView) {
    setView(nextView)
    window.scrollTo(0, 0)
    if (nextView === 'history' && user) {
      refreshHistory(historyQuery)
    }
  }

  async function handleOpenResultsTab() {
    if (generation.busy || loadingLastResult) return

    if (submitted && session) {
      setView('quiz')
      window.scrollTo(0, 0)
      return
    }

    if (session && currentSessionSavedAttempt) {
      setSubmitted(true)
      setSession((old) => ({
        ...old,
        initialAttempt: currentSessionSavedAttempt,
        id: (old?.id ?? 0) + 1,
      }))
      setView('quiz')
      window.scrollTo(0, 0)
      return
    }

    if (latestSavedHistoryItem) {
      const attempt = attemptsByQuizId[latestSavedHistoryItem.quiz_id]
      setLoadingLastResult(true)
      try {
        const data = await getQuiz(latestSavedHistoryItem.quiz_id)
        if (isSavedQuiz(data)) {
          setSubmitted(true)
          setSession((old) => ({
            data,
            filename: data.filename || latestSavedHistoryItem.filename,
            notice:
              latestSavedHistoryItem.provider === 'mock'
                ? 'Chế độ Mock · Câu hỏi kiểm thử, không sinh bằng AI.'
                : '',
            initialAttempt: attempt,
            id: (old?.id ?? 0) + 1,
          }))
          setView('quiz')
          window.scrollTo(0, 0)
        }
      } catch {
        setView('history')
      } finally {
        setLoadingLastResult(false)
      }
    }
  }

  function handleAuthSuccess(loggedInUser) {
    setUser(loggedInUser)
    setAttemptsByQuizId(loadAttemptsForUser(loggedInUser.id))
    setAuthModalMode('')
    setHistoryQuery('')
    refreshHistory('')
  }

  function handleLogout() {
    if (generation.busy) return
    clearAuthToken()
    setUser(null)
    setHistoryItems([])
    setHistoryError('')
    setHistoryQuery('')
    setAttemptsByQuizId(loadAttemptsForUser(null))
    generation.reset()
    if (session?.data?.quiz_id) {
      setSession(null)
      setSubmitted(false)
      if (view === 'quiz') {
        setView('generate')
      }
    }
  }

  function handleAttemptSaved(attempt) {
    if (!attempt?.quizId) return
    const updated = saveAttemptForUser(user?.id || null, attempt.quizId, attempt)
    setAttemptsByQuizId(updated)
  }

  function handleOpenFromHistory(nextSession) {
    setSubmitted(false)
    setSession((old) => ({ ...nextSession, initialAttempt: null, id: (old?.id ?? 0) + 1 }))
    setView('quiz')
    window.scrollTo(0, 0)
  }

  function handleOpenResultFromHistory(nextSession, savedAttempt) {
    setSubmitted(true)
    setSession((old) => ({
      ...nextSession,
      initialAttempt: savedAttempt,
      id: (old?.id ?? 0) + 1,
    }))
    setView('quiz')
    window.scrollTo(0, 0)
  }

  function handleDeletedFromHistory(deletedQuizId) {
    setHistoryItems((prev) => prev.filter((item) => item.quiz_id !== deletedQuizId))
    setAttemptsByQuizId(deleteAttemptForUser(user?.id || null, deletedQuizId))
    if (session?.data?.quiz_id === deletedQuizId) {
      setSession(null)
      setSubmitted(false)
      if (!generation.busy) generation.reset()
      if (view === 'quiz') {
        setView('generate')
      }
    }
  }

  const tabs = [
    {
      id: 'generate',
      Icon: FilePlus2,
      label: 'Tạo câu hỏi',
      disabled: false,
      active: view === 'generate',
      onClick: () => navigate('generate'),
    },
    {
      id: 'quiz',
      Icon: SquarePen,
      label: 'Làm bài',
      disabled: !session || submitted || generation.busy,
      active: view === 'quiz' && !submitted,
      onClick: () => navigate('quiz'),
    },
    {
      id: 'result',
      Icon: ChartNoAxesColumn,
      label: 'Kết quả',
      disabled: !canOpenResults,
      active: view === 'quiz' && submitted,
      onClick: handleOpenResultsTab,
    },
    {
      id: 'history',
      Icon: History,
      label: 'Lịch sử',
      count: user && historyItems.length > 0 ? historyItems.length : 0,
      disabled: false,
      active: view === 'history',
      onClick: () => navigate('history'),
    },
  ]

  return (
    <>
      <header>
        <nav aria-label="Điều hướng">
          <button
            type="button"
            className="wordmark"
            aria-label="QuizGen · Tạo câu hỏi"
            onClick={() => navigate('generate')}
          >
            <img src="/favicon.svg" width="40" height="40" alt="" />
            <span>
              Quiz<em>Gen</em>
            </span>
          </button>

          <div className="tabs">
            {tabs.map(({ id, Icon, label, count, disabled, active, onClick }) => (
              <button
                key={id}
                type="button"
                className={'tab' + (active ? ' active' : '')}
                aria-current={active ? 'page' : undefined}
                disabled={disabled}
                onClick={onClick}
              >
                <Icon size={18} />
                <span>{label}</span>
                {count > 0 && <span className="tab-badge">{count}</span>}
              </button>
            ))}
          </div>

          <div className="nav-actions">
            <button
              type="button"
              className="btn help"
              aria-label="Hướng dẫn"
              onClick={() => setHelp(true)}
            >
              <CircleHelp size={18} />
              <span>Hướng dẫn</span>
            </button>

            {user ? (
              <div className="user-chip">
                <span className="user-avatar" aria-hidden="true">
                  {userInitial(user.full_name)}
                </span>
                <span className="user-fullname" title={user.email}>
                  {user.full_name}
                </span>
                <button
                  type="button"
                  className="logout-btn"
                  aria-label="Đăng xuất"
                  title={generation.busy ? 'Đang tạo bộ câu hỏi…' : 'Đăng xuất'}
                  disabled={generation.busy}
                  onClick={handleLogout}
                >
                  <LogOut size={16} />
                  <span>Đăng xuất</span>
                </button>
              </div>
            ) : (
              <button
                type="button"
                className="btn primary small auth-nav-btn"
                onClick={() => setAuthModalMode('login')}
              >
                <LogIn size={16} />
                <span>Đăng nhập</span>
              </button>
            )}
          </div>
        </nav>
      </header>

      <main>
        <div hidden={view !== 'generate'}>
          <GeneratePage
            generation={generation}
            onOpen={() => navigate('quiz')}
            session={session}
            submitted={submitted}
          />
        </div>

        {session && (
          <div hidden={view !== 'quiz'}>
            <QuizPage
              key={session.id}
              session={session}
              active={view === 'quiz'}
              submitted={submitted}
              setSubmitted={setSubmitted}
              initialAttempt={session.initialAttempt || null}
              onAttemptSaved={handleAttemptSaved}
            />
          </div>
        )}

        <div hidden={view !== 'history'}>
          <HistoryPage
            active={view === 'history'}
            user={user}
            items={historyItems}
            attemptsByQuizId={attemptsByQuizId}
            loading={historyLoading}
            error={historyError}
            query={historyQuery}
            setQuery={setHistoryQuery}
            onRefresh={refreshHistory}
            onOpenAuth={(mode) => setAuthModalMode(mode)}
            onOpenQuiz={handleOpenFromHistory}
            onOpenResult={handleOpenResultFromHistory}
            onDeleted={handleDeletedFromHistory}
            onGoCreate={() => navigate('generate')}
          />
        </div>
      </main>

      {help && (
        <Modal title="Hướng dẫn sử dụng" onClose={() => setHelp(false)}>
          <ol className="guide">
            <li>Chọn tài liệu PDF có văn bản, DOCX hoặc PPTX. Giới hạn mỗi tệp là 25 MB.</li>
            <li>
              Chọn số câu, độ khó và cấu hình ở mục <b>Tùy chọn nâng cao</b> (DeepSeek, Gemini
              hoặc mở đề JSON dự phòng). Mock dùng cho kiểm thử nhanh.
            </li>
            <li>
              Dùng phím ← và → hoặc danh sách câu hỏi để chuyển câu. Bấm <b>Đánh dấu</b> ở câu còn
              phân vân. Chạm vào cờ vàng để bỏ dấu.
            </li>
            <li>
              Trả lời hết các câu rồi nộp bài. Bạn có thể xem lại câu đã đánh dấu, đọc lời giải chi
              tiết hoặc xuất đề PDF để in.
            </li>
            <li>
              <b>Đăng nhập tài khoản</b> để lưu các bộ câu hỏi đã tạo vào mục <b>Lịch sử</b>; kết
              quả lượt nộp gần nhất được lưu trên trình duyệt này để xem lại ở mục <b>Kết quả</b>.
            </li>
          </ol>
          <button type="button" className="btn primary wide" onClick={() => setHelp(false)}>
            Đã hiểu
          </button>
        </Modal>
      )}

      {authModalMode && (
        <AuthModal
          initialMode={authModalMode}
          onClose={() => setAuthModalMode('')}
          onSuccess={handleAuthSuccess}
        />
      )}
    </>
  )
}
