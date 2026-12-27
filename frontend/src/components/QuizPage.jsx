import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  ChartPie,
  ChevronDown,
  CircleCheck,
  CircleX,
  Download,
  FileJson,
  FileText,
  Flag,
  Lightbulb,
  RotateCcw,
  Send,
} from 'lucide-react'
import { LETTERS, formatOptionText } from '../quizUtils'
import { Track, Modal } from './Shared'
import PrintSheet from './PrintSheet'

function Score({ score, total }) {
  const percent = Math.round((100 * score) / total)
  return (
    <div className="card score">
      <h2>
        <ChartPie size={22} />
        Tổng quan
      </h2>
      <div className="result-line">
        <div className="donut" style={{ '--score': percent + '%' }}>
          <b>{percent}%</b>
        </div>
        <div className="metrics">
          <h3>
            {score}/{total} câu
          </h3>
          <div className="metric">
            <span className="ok">
              <CircleCheck size={17} />
            </span>
            Trả lời đúng<b>{score}</b>
          </div>
          <div className="metric">
            <span className="wrong">
              <CircleX size={17} />
            </span>
            Trả lời sai<b>{total - score}</b>
          </div>
        </div>
      </div>
    </div>
  )
}

function QuestionList({ questions, answers, submitted, current, flags, goTo, wrong }) {
  const answered = Object.keys(answers).length
  const legend = submitted
    ? [
        ['Đúng', '#d6f9ea', '#80d9b9'],
        ['Sai', '#ffe2e6', '#ffa9b4'],
      ]
    : [
        ['Đang xem', '#315ef6', '#315ef6'],
        ['Đã chọn', '#e7efff', '#bdd2ff'],
        ['Chưa làm', '#fff', '#c8d2e4'],
      ]
  function jump(indices) {
    goTo(indices.find((i) => i > current) ?? indices[0])
  }
  return (
    <div className={'card qa' + (submitted ? ' reviewnav' : '')}>
      <div className="row step-head">
        <h2>Danh sách câu hỏi</h2>
        {!submitted && (
          <span
            className="chip"
            aria-label={'Đã trả lời ' + answered + ' trên ' + questions.length + ' câu'}
          >
            {answered}/{questions.length} câu
          </span>
        )}
      </div>
      {!submitted && <Track value={answered} total={questions.length} />}
      <div className="qa-grid">
        {questions.map((q, i) => {
          const correct = q.correct_answer === answers[i]
          const marked = flags.includes(i)
          const status = submitted
            ? correct
              ? 'đúng'
              : 'sai'
            : answers[i]
              ? 'đã trả lời'
              : 'chưa trả lời'
          const color = submitted
            ? correct
              ? 'good'
              : 'bad'
            : current === i
              ? 'now'
              : answers[i]
                ? 'answered'
                : ''
          return (
            <button
              key={i}
              className={'number ' + color + (submitted && i === current ? ' focus' : '')}
              aria-label={'Câu ' + (i + 1) + ', ' + status + (marked ? ', đã đánh dấu' : '')}
              aria-current={i === current ? 'step' : undefined}
              onClick={() => goTo(i)}
            >
              {i + 1}
              {marked && (
                <span className="corner-flag">
                  <Flag size={13} fill="currentColor" strokeWidth={2.5} />
                </span>
              )}
            </button>
          )
        })}
      </div>
      <div className="legend">
        {legend.map(([label, bg, border]) => (
          <span key={label}>
            <i style={{ '--bg': bg, '--border': border }} />
            {label}
          </span>
        ))}
      </div>
      {flags.length > 0 && (
        <button className="jump-flags" onClick={() => jump(flags)}>
          <Flag size={17} fill="currentColor" />
          Câu đã đánh dấu ({flags.length})<ArrowRight size={17} className="right" />
        </button>
      )}
      {submitted && wrong.length > 0 && (
        <button className="btn" onClick={() => jump(wrong)}>
          Xem câu sai {wrong.length > 1 ? 'tiếp theo' : ''}
          <ArrowRight size={17} />
        </button>
      )}
    </div>
  )
}

function Choices({ question, chosen, submitted, onAnswer }) {
  return (
    <div className="choices" role="group" aria-labelledby="question-stem">
      {question.options.map((option, i) => {
        const letter = LETTERS[i]
        const correct = letter === question.correct_answer
        const selected = chosen === letter
        const state = submitted
          ? correct
            ? 'good'
            : selected
              ? 'bad'
              : ''
          : selected
            ? 'selected'
            : ''
        return (
          <button
            className={'row choice ' + state}
            key={letter}
            aria-pressed={selected}
            disabled={submitted}
            onClick={() => onAnswer(letter)}
          >
            <span className="letter">{letter}</span>
            <span>{formatOptionText(option, letter)}</span>
            {!submitted ? (
              <span className="radio right" />
            ) : correct ? (
              <span className="ok right">
                <CircleCheck size={16} />
                {selected ? 'Bạn chọn đúng' : 'Đáp án đúng'}
              </span>
            ) : selected ? (
              <span className="wrong right">
                <CircleX size={16} />
                Bạn đã chọn
              </span>
            ) : null}
          </button>
        )
      })}
    </div>
  )
}

export default function QuizPage({
  session,
  active,
  submitted,
  setSubmitted,
  initialAttempt = null,
  onAttemptSaved,
}) {
  const { data: quiz, filename, notice } = session
  const { questions, topic_summary: summary } = quiz
  const total = questions.length
  const initialAnswers = initialAttempt?.answers || {}
  const initialFlags = Array.isArray(initialAttempt?.flags) ? initialAttempt.flags : []
  const firstWrong = submitted
    ? questions.findIndex((q, i) => q.correct_answer !== initialAnswers[i])
    : -1
  const [current, setCurrent] = useState(firstWrong >= 0 ? firstWrong : 0)
  const [answers, setAnswers] = useState(initialAnswers)
  const [flags, setFlags] = useState(initialFlags)
  const [dialog, setDialog] = useState('')
  const [warning, setWarning] = useState(false)
  const [printMode, setPrintMode] = useState('student')
  const [printDate, setPrintDate] = useState('')
  const panel = useRef(null)
  const question = questions[current]
  const marked = flags.includes(current)
  const chosen = answers[current]
  const correct = chosen === question.correct_answer
  const wrong = questions.flatMap((q, i) => (q.correct_answer === answers[i] ? [] : [i]))
  const unanswered = questions.flatMap((_, i) => (answers[i] ? [] : [i]))
  const subject = quiz.title?.trim() || 'Bài trắc nghiệm'
  function toggleFlag() {
    setFlags((prev) =>
      prev.includes(current)
        ? prev.filter((i) => i !== current)
        : [...prev, current].sort((a, b) => a - b),
    )
  }
  function goTo(index) {
    setCurrent(index)
    setDialog('')
    if (panel.current) {
      const { top } = panel.current.getBoundingClientRect()
      if (top < 0 || top > window.innerHeight / 2) panel.current.scrollIntoView({ block: 'start' })
    }
  }
  useEffect(() => {
    if (!active || dialog) return
    function keyboard(e) {
      if (
        e.altKey ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        document.querySelector('dialog[open]') ||
        ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)
      )
        return
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault()
        goTo(Math.min(total - 1, Math.max(0, current + (e.key === 'ArrowLeft' ? -1 : 1))))
      }
    }
    window.addEventListener('keydown', keyboard)
    return () => window.removeEventListener('keydown', keyboard)
  }, [active, dialog, current, total])
  useEffect(() => {
    if (submitted || Object.keys(answers).length === 0) return undefined
    function handleBeforeUnload(e) {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', handleBeforeUnload)
    return () => window.removeEventListener('beforeunload', handleBeforeUnload)
  }, [submitted, answers])
  function downloadJson() {
    const payload = {
      ...(quiz.title ? { title: quiz.title } : {}),
      ...(filename ? { filename } : {}),
      topic_summary: summary || '',
      questions: questions.map((q, idx) => ({
        id: q.id ?? idx + 1,
        question: q.question,
        options: q.options,
        correct_answer: q.correct_answer,
        explanation: q.explanation || '',
      })),
    }
    const baseName =
      (filename || 'quiz')
        .replace(/\.[^.]+$/, '')
        .replace(/[^\p{L}\p{N}_-]+/gu, '_')
        .replace(/^_+|_+$/g, '') || 'quiz'
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: 'application/json;charset=utf-8',
    })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${baseName}_${total}cau.json`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  }
  function requestSubmit() {
    if (submitted) return
    if (unanswered.length) {
      setWarning(true)
      goTo(unanswered[0])
      return
    }
    setDialog('submit')
  }
  function complete() {
    setDialog('')
    setSubmitted(true)
    setCurrent(wrong[0] ?? 0)
    window.scrollTo(0, 0)
    onAttemptSaved?.({
      quizId: quiz.quiz_id || '',
      answers,
      flags,
      score: total - wrong.length,
      total,
      submittedAt: new Date().toISOString(),
    })
  }
  function restart() {
    setAnswers({})
    setFlags([])
    setSubmitted(false)
    setCurrent(0)
    setWarning(false)
    setDialog('')
    window.scrollTo(0, 0)
  }
  function print(mode) {
    setPrintMode(mode)
    setPrintDate(new Date().toLocaleDateString('vi-VN'))
    setDialog('')
    window.requestAnimationFrame(() => window.requestAnimationFrame(() => window.print()))
  }
  const last = current === total - 1
  return (
    <>
      <div className="hero">
        <div className="quiz-title">
          <h1>{submitted ? 'Kết quả bài làm' : subject}</h1>
          <div className="meta">
            <FileText size={17} />
            <b title={filename}>{filename}</b>
            <span className="dot" />
            <span>{total} câu hỏi</span>
          </div>
        </div>
        <div className="actions">
          <button
            type="button"
            className="btn"
            title="Lưu tệp JSON dự phòng để mở lại không cần mạng"
            onClick={downloadJson}
          >
            <FileJson size={18} />
            Lưu JSON
          </button>
          <button className="btn" onClick={() => setDialog('pdf')}>
            <Download size={18} />
            Xuất PDF
            <ChevronDown size={16} />
          </button>
          {submitted ? (
            <button className="btn primary" onClick={() => setDialog('retry')}>
              <RotateCcw size={18} />
              Làm lại
            </button>
          ) : (
            <button className="btn primary" onClick={requestSubmit}>
              <Send size={17} />
              Nộp bài
            </button>
          )}
        </div>
      </div>
      {notice && <div className="session-notice">{notice}</div>}
      <div className="grid">
        <article className={'card quiz' + (submitted ? ' review' : '')} ref={panel}>
          <div className="row split">
            <div className="kicker" aria-live="polite">
              Câu {current + 1} <span>/ {total}</span>
            </div>
            {!submitted ? (
              <button
                className={'flag-toggle' + (marked ? ' marked' : '')}
                aria-pressed={marked}
                title={marked ? 'Bỏ đánh dấu câu này' : 'Đánh dấu để xem lại trước khi nộp'}
                onClick={toggleFlag}
              >
                <Flag size={16} fill={marked ? 'currentColor' : 'none'} />
                {marked ? 'Đã đánh dấu' : 'Đánh dấu'}
              </button>
            ) : (
              <div className="row verdict">
                {marked && (
                  <span className="flag-result" title="Đã đánh dấu">
                    <Flag size={17} fill="currentColor" />
                    <span>Đã đánh dấu</span>
                  </span>
                )}
                {correct ? (
                  <span className="chip right-answer">
                    <CircleCheck size={15} />
                    Chính xác
                  </span>
                ) : (
                  <span className="chip">
                    <CircleX size={15} />
                    Chưa đúng
                  </span>
                )}
              </div>
            )}
          </div>
          {warning && unanswered.length > 0 && !submitted && (
            <p role="alert" className="alert">
              Còn {unanswered.length} câu chưa trả lời. Bạn cần chọn đủ đáp án trước khi nộp bài.
            </p>
          )}
          <h2 id="question-stem">{question.question}</h2>
          <Choices
            question={question}
            submitted={submitted}
            chosen={chosen}
            onAnswer={(letter) => {
              setWarning(false)
              setAnswers((prev) => ({ ...prev, [current]: letter }))
            }}
          />
          {submitted && (
            <div className="solution">
              <b className="row">
                <Lightbulb size={18} />
                Giải thích
              </b>
              <p>{question.explanation || 'Câu hỏi này chưa có lời giải chi tiết.'}</p>
            </div>
          )}
          <div className="navigator row split">
            <button className="btn" onClick={() => goTo(current - 1)} disabled={!current}>
              <ArrowLeft size={18} />
              Câu trước
            </button>
            <small className="row">
              Dùng{' '}
              <span className="key">
                <ArrowLeft size={14} />
              </span>
              <span className="key">
                <ArrowRight size={14} />
              </span>{' '}
              để chuyển câu
            </small>
            {last && !submitted ? (
              <button className="btn primary" onClick={requestSubmit}>
                Nộp bài
                <Send size={17} />
              </button>
            ) : (
              <button className="btn primary" onClick={() => goTo(last ? 0 : current + 1)}>
                {last ? 'Về câu 1' : 'Câu tiếp'}
                <ArrowRight size={18} />
              </button>
            )}
          </div>
        </article>
        <aside>
          {submitted && <Score score={total - wrong.length} total={total} />}
          <QuestionList
            questions={questions}
            answers={answers}
            submitted={submitted}
            current={current}
            flags={flags}
            goTo={goTo}
            wrong={wrong}
          />
          {!submitted && summary && (
            <div className="card summary">
              <h2>
                <BookOpen size={21} />
                Tóm tắt tài liệu
              </h2>
              <p>{summary}</p>
            </div>
          )}
        </aside>
      </div>
      {dialog === 'submit' && (
        <Modal title="Nộp bài và chấm điểm?" onClose={() => setDialog('')}>
          <p>
            Bạn đã trả lời {total}/{total} câu. Sau khi nộp, bạn không thể đổi đáp án.
          </p>
          {flags.length > 0 && (
            <div className="flag-summary">
              <b className="row">
                <Flag size={17} fill="currentColor" />
                Còn {flags.length} câu đã đánh dấu
              </b>
              <p>Chọn số câu để xem lại trước khi nộp.</p>
              <div className="flag-list">
                {flags.map((i) => (
                  <button key={i} aria-label={'Xem lại câu ' + (i + 1)} onClick={() => goTo(i)}>
                    {i + 1}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="dialog-actions">
            <button className="btn" onClick={() => setDialog('')}>
              Quay lại
            </button>
            <button className="btn primary" onClick={complete}>
              Xác nhận nộp
            </button>
          </div>
        </Modal>
      )}
      {dialog === 'retry' && (
        <Modal title="Làm lại bài?" onClose={() => setDialog('')}>
          <p>Bắt đầu lượt mới sẽ xóa câu trả lời, điểm số và dấu cờ của lượt này.</p>
          <div className="dialog-actions">
            <button className="btn" onClick={() => setDialog('')}>
              Hủy
            </button>
            <button className="btn primary" onClick={restart}>
              Làm lại từ đầu
            </button>
          </div>
        </Modal>
      )}
      {dialog === 'pdf' && (
        <Modal title="Xuất PDF" onClose={() => setDialog('')}>
          <p>Chọn nội dung, sau đó chọn lưu dưới dạng PDF trong cửa sổ in.</p>
          <div className="dialog-actions">
            <button className="btn" onClick={() => print('student')}>
              Chỉ đề bài
            </button>
            <button className="btn primary" onClick={() => print('answer-key')}>
              Đề và đáp án
            </button>
          </div>
        </Modal>
      )}
      {active && (
        <PrintSheet quiz={quiz} filename={filename} printMode={printMode} printDate={printDate} />
      )}
    </>
  )
}
