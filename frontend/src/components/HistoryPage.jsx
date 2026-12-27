import { useState } from 'react'
import {
  ArrowRight,
  ChartNoAxesColumn,
  CircleCheck,
  Clock,
  Download,
  FilePlus2,
  FileText,
  History,
  LogIn,
  RefreshCw,
  Search,
  Trash2,
  UserPlus,
} from 'lucide-react'
import { deleteQuiz, getQuiz } from '../services/api'
import { isSavedQuiz } from '../quizUtils'
import { Modal } from './Shared'
import PrintSheet from './PrintSheet'
import pdfIcon from '../assets/pdf.svg'

const DIFFICULTY_LABELS = {
  progressive: 'Tăng dần',
  easy: 'Dễ',
  medium: 'Trung bình',
  hard: 'Khó',
}

const PROVIDER_LABELS = {
  mock: 'Mock',
  deepseek: 'DeepSeek',
  gemini: 'Gemini',
}

function formatDateTime(isoString) {
  if (!isoString) return ''
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function HistoryPage({
  active,
  user,
  items,
  attemptsByQuizId = {},
  loading,
  error,
  query,
  setQuery,
  onRefresh,
  onOpenAuth,
  onOpenQuiz,
  onOpenResult,
  onDeleted,
  onGoCreate,
}) {
  const [busyId, setBusyId] = useState('')
  const [actionError, setActionError] = useState('')
  const [pdfTarget, setPdfTarget] = useState(null)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [printJob, setPrintJob] = useState(null)

  async function openForPractice(item, savedAttempt = null) {
    if (busyId) return
    setBusyId(item.quiz_id)
    setActionError('')
    try {
      const data = await getQuiz(item.quiz_id)
      if (!isSavedQuiz(data)) {
        throw new Error('Bộ câu hỏi này không có dữ liệu hợp lệ.')
      }
      const nextSession = {
        data,
        filename: data.filename || item.filename,
        notice:
          item.provider === 'mock'
            ? 'Chế độ Mock · Câu hỏi kiểm thử, không sinh bằng AI.'
            : '',
      }
      if (savedAttempt && onOpenResult) {
        onOpenResult(nextSession, savedAttempt)
      } else {
        onOpenQuiz(nextSession)
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Không mở được bộ câu hỏi.')
    } finally {
      setBusyId('')
    }
  }

  async function printFromHistory(mode) {
    if (!pdfTarget || busyId) return
    const target = pdfTarget
    setPdfTarget(null)
    setBusyId(target.quiz_id)
    setActionError('')
    try {
      const data = await getQuiz(target.quiz_id)
      if (!isSavedQuiz(data)) {
        throw new Error('Bộ câu hỏi này không có dữ liệu hợp lệ để xuất PDF.')
      }
      setPrintJob({
        quiz: data,
        filename: data.filename || target.filename,
        printMode: mode,
        printDate: new Date().toLocaleDateString('vi-VN'),
      })
      window.requestAnimationFrame(() => window.requestAnimationFrame(() => window.print()))
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Không xuất được PDF.')
    } finally {
      setBusyId('')
    }
  }

  async function confirmDelete() {
    if (!deleteTarget || busyId) return
    const target = deleteTarget
    setBusyId(target.quiz_id)
    setActionError('')
    try {
      await deleteQuiz(target.quiz_id)
      setDeleteTarget(null)
      onDeleted(target.quiz_id)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Không xóa được bộ câu hỏi.')
    } finally {
      setBusyId('')
    }
  }

  return (
    <>
      <section className="hero history-hero">
        <div>
          <h1>
            Lịch sử <em>bộ câu hỏi</em>
          </h1>
          <p>
            {user
              ? `Các bộ câu hỏi đã lưu cho ${user.full_name} (${user.email}).`
              : 'Đăng nhập để tự động lưu lịch sử, làm lại và xuất PDF bất cứ lúc nào.'}
          </p>
        </div>

        {user && (
          <form
            className="history-search"
            onSubmit={(e) => {
              e.preventDefault()
              onRefresh(query)
            }}
          >
            <span className="history-search-box">
              <Search size={17} />
              <input
                type="text"
                placeholder="Tìm theo tên tài liệu…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </span>
            <button type="submit" className="btn small" disabled={loading}>
              Tìm
            </button>
            <button
              type="button"
              className="btn small"
              disabled={loading}
              onClick={() => onRefresh(query)}
            >
              <RefreshCw size={15} className={loading ? 'spin' : ''} />
              Làm mới
            </button>
          </form>
        )}
      </section>

      {!user ? (
        <article className="card history-empty">
          <div className="badge history-empty-icon">
            <History size={26} />
          </div>
          <h2>Đăng nhập để lưu lịch sử bộ câu hỏi</h2>
          <p>
            Mỗi bộ câu hỏi bạn tạo sau khi đăng nhập sẽ được lưu bền vững vào tài khoản trong
            PostgreSQL để mở lại, làm mới hoặc xuất đề PDF. Kết quả lượt nộp gần nhất được lưu trên
            trình duyệt này để xem lại nhanh.
          </p>
          <div className="history-empty-actions">
            <button type="button" className="btn primary" onClick={() => onOpenAuth('login')}>
              <LogIn size={17} />
              Đăng nhập
            </button>
            <button type="button" className="btn" onClick={() => onOpenAuth('register')}>
              <UserPlus size={17} />
              Đăng ký tài khoản mới
            </button>
          </div>
        </article>
      ) : (
        <article className="card history-panel">
          {(error || actionError) && (
            <div className="alert history-alert" role="alert">
              {actionError || error}
            </div>
          )}

          {loading && items.length === 0 ? (
            <div className="history-empty-inline">
              <p>Đang tải danh sách bộ câu hỏi…</p>
            </div>
          ) : items.length === 0 ? (
            <div className="history-empty-inline">
              <h2>
                {query.trim()
                  ? 'Không tìm thấy bộ câu hỏi phù hợp'
                  : 'Bạn chưa có bộ câu hỏi nào được lưu'}
              </h2>
              <p>
                {query.trim()
                  ? 'Hãy thử từ khóa khác hoặc xóa bộ lọc để xem toàn bộ lịch sử.'
                  : 'Tạo bộ câu hỏi đầu tiên từ tài liệu PDF, DOCX hoặc PPTX — kết quả sẽ tự động lưu tại đây.'}
              </p>
              <button type="button" className="btn primary" onClick={onGoCreate}>
                <FilePlus2 size={17} />
                Tạo bộ câu hỏi ngay
              </button>
            </div>
          ) : (
            <ul className="history-list">
              {items.map((item) => {
                const ext = (item.file_type || '').replace('.', '').toUpperCase()
                const busy = busyId === item.quiz_id
                const attempt = attemptsByQuizId[item.quiz_id] || null
                const percent =
                  attempt && attempt.total > 0
                    ? Math.round((100 * attempt.score) / attempt.total)
                    : null

                return (
                  <li key={item.quiz_id} className="history-row">
                    <div className="history-icon">
                      {ext === 'PDF' ? (
                        <img src={pdfIcon} width={40} height={48} alt="" />
                      ) : (
                        <FileText
                          size={36}
                          color={ext === 'DOCX' ? '#345fe9' : '#cb572a'}
                        />
                      )}
                    </div>

                    <div className="history-info">
                      <div className="history-title-line">
                        <b className="filename" title={item.filename}>
                          {item.filename}
                        </b>
                        <span className="history-date">
                          <Clock size={14} />
                          {formatDateTime(item.created_at)}
                        </span>
                      </div>

                      <div className="history-tags">
                        <span className="chip">{item.question_count} câu hỏi</span>
                        {attempt && (
                          <span className="history-score-pill">
                            <CircleCheck size={14} />
                            Đã làm: {attempt.score}/{attempt.total} ({percent}%)
                          </span>
                        )}
                        <span className="history-pill">
                          {DIFFICULTY_LABELS[item.difficulty] || item.difficulty}
                        </span>
                        <span className="history-pill">
                          {PROVIDER_LABELS[item.provider] || item.provider}
                        </span>
                        {item.focus_topics && (
                          <span className="history-pill" title={item.focus_topics}>
                            Chủ đề: {item.focus_topics}
                          </span>
                        )}
                      </div>

                      {item.topic_summary && (
                        <p className="history-summary">{item.topic_summary}</p>
                      )}
                    </div>

                    <div className="history-actions">
                      {attempt && (
                        <button
                          type="button"
                          className="btn small"
                          disabled={busy}
                          onClick={() => openForPractice(item, attempt)}
                        >
                          <ChartNoAxesColumn size={15} />
                          Xem kết quả
                        </button>
                      )}
                      <button
                        type="button"
                        className="btn primary small"
                        disabled={busy}
                        onClick={() => openForPractice(item)}
                      >
                        {busy ? 'Đang mở…' : attempt ? 'Làm lại' : 'Vào làm bài'}
                        <ArrowRight size={15} />
                      </button>
                      <button
                        type="button"
                        className="btn small"
                        disabled={busy}
                        onClick={() => setPdfTarget(item)}
                      >
                        <Download size={15} />
                        Xuất PDF
                      </button>
                      <button
                        type="button"
                        className="btn small danger-btn"
                        aria-label={`Xóa ${item.filename}`}
                        disabled={busy}
                        onClick={() => setDeleteTarget(item)}
                      >
                        <Trash2 size={15} />
                      </button>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </article>
      )}

      {pdfTarget && (
        <Modal title="Xuất PDF" onClose={() => setPdfTarget(null)}>
          <p>
            Chọn nội dung cho <b>{pdfTarget.filename}</b>, sau đó chọn lưu dưới dạng PDF trong cửa
            sổ in.
          </p>
          <div className="dialog-actions">
            <button type="button" className="btn" onClick={() => printFromHistory('student')}>
              Chỉ đề bài
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => printFromHistory('answer-key')}
            >
              Đề và đáp án
            </button>
          </div>
        </Modal>
      )}

      {deleteTarget && (
        <Modal
          title="Xóa bộ câu hỏi khỏi lịch sử?"
          onClose={() => setDeleteTarget(null)}
          busy={Boolean(busyId)}
        >
          <p>
            Bộ câu hỏi từ <b>{deleteTarget.filename}</b> ({deleteTarget.question_count} câu) sẽ bị
            xóa vĩnh viễn khỏi lịch sử tài khoản.
          </p>
          <div className="dialog-actions">
            <button
              type="button"
              className="btn"
              disabled={Boolean(busyId)}
              onClick={() => setDeleteTarget(null)}
            >
              Hủy
            </button>
            <button
              type="button"
              className="btn danger-solid"
              disabled={Boolean(busyId)}
              onClick={confirmDelete}
            >
              {busyId ? 'Đang xóa…' : 'Xóa bộ câu hỏi'}
            </button>
          </div>
        </Modal>
      )}

      {active && printJob && (
        <PrintSheet
          quiz={printJob.quiz}
          filename={printJob.filename}
          printMode={printJob.printMode}
          printDate={printJob.printDate}
        />
      )}
    </>
  )
}
