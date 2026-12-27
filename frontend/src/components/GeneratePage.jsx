import { useRef, useState } from 'react'
import {
  ArrowLeftRight,
  ArrowRight,
  ChartNoAxesColumnIncreasing,
  Check,
  ChevronDown,
  CircleCheck,
  ClipboardCheck,
  CloudUpload,
  FileJson,
  FileSearch,
  FileText,
  Info,
  Lightbulb,
  LoaderCircle,
  Settings2,
  SlidersHorizontal,
  Sparkles,
  Upload,
  X,
} from 'lucide-react'
import { Modal, Track } from './Shared'
import { providers } from '../hooks/useGeneration'
import { formatBytes } from '../quizUtils'
import plane from '../assets/plane.svg'
import books from '../assets/books.svg'
import pdf from '../assets/pdf.svg'
import upload from '../assets/upload.svg'

function formatDurationMs(ms) {
  if (!Number.isFinite(ms) || ms <= 0) return ''
  const sec = ms / 1000
  if (sec < 60) return sec.toFixed(1).replace('.', ',') + ' giây'
  const mins = Math.floor(sec / 60)
  const rem = Math.round(sec % 60)
  return `${mins} phút ${String(rem).padStart(2, '0')} giây`
}

function formatElapsed(sec) {
  if (!Number.isFinite(sec) || sec < 0) return '0s'
  if (sec < 60) return `${sec}s`
  const mins = Math.floor(sec / 60)
  const rem = sec % 60
  return `${mins}p ${String(rem).padStart(2, '0')}s`
}

function FileArea({ generation: g }) {
  const { fromJson, busy, file, saved, chooseFile, chooseJson, status } = g
  const [drag, setDrag] = useState(false)
  const input = useRef(null)
  const selected = fromJson ? saved : file
  const pick = fromJson ? chooseJson : chooseFile
  const ext = selected?.name.split('.').pop().toUpperCase()
  const uploaded =
    !fromJson && ['create', 'queued', 'processing', 'fetch', 'ready', 'timeout'].includes(status.phase)
  return (
    <div
      className={drag ? 'drag' : ''}
      onDragOver={(e) => {
        e.preventDefault()
        if (!busy) setDrag(true)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setDrag(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        setDrag(false)
        if (!busy && e.dataTransfer.files.length) pick(e.dataTransfer.files[0])
      }}
    >
      <input
        hidden
        ref={input}
        type="file"
        aria-label={fromJson ? 'Chọn đề JSON' : 'Chọn tài liệu'}
        accept={fromJson ? '.json' : '.pdf,.docx,.pptx'}
        onChange={(e) => {
          if (e.target.files[0]) pick(e.target.files[0])
          e.target.value = ''
        }}
      />
      <div className="row field-head">
        <h2>
          <span className="badge">
            <CloudUpload size={22} />
          </span>
          {fromJson ? 'Bộ câu hỏi đã lưu' : 'Tài liệu học tập'}
        </h2>
        <small className="right">{fromJson ? 'JSON' : 'PDF, DOCX, PPTX'} · Tối đa 25 MB</small>
      </div>
      {selected ? (
        <div className="row file">
          {ext === 'PDF' ? (
            <img src={pdf} width={45} height={54} alt="" />
          ) : fromJson ? (
            <FileJson color="#345fe9" size={38} />
          ) : (
            <FileText color={ext === 'DOCX' ? '#345fe9' : '#cb572a'} size={38} />
          )}
          <div>
            <b className="filename" title={selected.name}>
              {selected.name}
            </b>
            <p>
              {formatBytes(selected.size).replace('.', ',')}
              <span className="dot" />
              <span className="ok">
                <CircleCheck size={16} />
                {fromJson
                  ? saved.data.questions.length + ' câu'
                  : uploaded
                    ? 'Đã tải lên'
                    : 'Đã chọn tệp'}
              </span>
            </p>
          </div>
          <button
            className="btn small right"
            aria-label="Đổi tệp"
            onClick={() => input.current.click()}
          >
            <ArrowLeftRight size={16} />
            Đổi tệp
          </button>
          <button className="muted" aria-label="Bỏ tệp" onClick={() => pick(null)}>
            <X size={18} />
          </button>
        </div>
      ) : (
        <div
          className="upload"
          onClick={(e) => {
            if (!e.target.closest('button')) input.current.click()
          }}
        >
          <img src={upload} width={80} height={76} alt="" />
          <div>
            <b>{fromJson ? 'Kéo thả tệp JSON vào đây' : 'Kéo thả tài liệu vào đây'}</b>
            <p>{fromJson ? 'Dùng đề đã lưu, không gọi AI' : 'Hỗ trợ PDF có văn bản, DOCX và PPTX'}</p>
          </div>
          <button className="btn right" onClick={() => input.current.click()}>
            Chọn tệp
          </button>
        </div>
      )}
    </div>
  )
}

function Progress({ generation: g }) {
  const {
    file,
    fromJson,
    saved,
    elapsedSec,
    status: { phase, count, durationMs },
  } = g
  const ready = phase === 'ready'
  const elapsedLabel = elapsedSec > 0 ? ` (${formatElapsed(elapsedSec)})` : ''
  const doneDuration = formatDurationMs(durationMs)
  const steps = fromJson
    ? [
        [Upload, 'Chọn tệp câu hỏi', saved ? 'Đã chọn tệp JSON' : 'Chọn tệp JSON từ máy tính'],
        [FileSearch, 'Kiểm tra dữ liệu', saved ? 'Định dạng hợp lệ' : 'Kiểm tra câu hỏi và đáp án'],
        [ClipboardCheck, 'Sẵn sàng làm bài', ready ? count + ' câu hỏi' : 'Mở bộ câu hỏi đã lưu'],
      ]
    : [
        [
          Upload,
          'Chọn tài liệu',
          file
            ? 'Đã chọn 1 tài liệu ' + file.name.split('.').pop().toUpperCase()
            : 'Chọn tệp từ máy tính của bạn',
        ],
        [
          FileSearch,
          'Đọc tài liệu',
          { upload: 'Đang tải tài liệu lên…', create: 'Đang gửi yêu cầu…', queued: 'Đang chờ xử lý…' }[
            phase
          ] ||
            (['processing', 'fetch', 'ready'].includes(phase)
              ? 'Đã tiếp nhận tài liệu'
              : 'Trích xuất nội dung từ tệp'),
        ],
        [
          Sparkles,
          'Tạo và kiểm tra câu hỏi',
          phase === 'processing'
            ? 'Đang tạo và kiểm tra câu hỏi…' + elapsedLabel
            : phase === 'timeout'
              ? 'Đã tạm dừng theo dõi'
              : ready
                ? 'Đã tạo ' + count + ' câu hỏi' + (doneDuration ? ' · ' + doneDuration : '')
                : 'Tạo câu hỏi và đối chiếu đáp án',
        ],
        [
          ClipboardCheck,
          'Sẵn sàng làm bài',
          phase === 'fetch' ? 'Đang tải bộ câu hỏi…' : 'Bắt đầu luyện tập với bộ câu hỏi',
        ],
      ]
  const done = ready
    ? steps.length
    : fromJson
      ? saved
        ? 2
        : 0
      : phase === 'fetch'
        ? 3
        : ['processing', 'timeout'].includes(phase)
          ? 2
          : file
            ? 1
            : 0
  return (
    <aside>
      <div className="card steps" aria-live="polite">
        <div className="row step-head">
          <h2>Tiến trình tạo đề</h2>
          <span className="chip">
            {done}/{steps.length} bước
          </span>
        </div>
        <Track value={done} total={steps.length} />
        {steps.map(([Icon, title, detail], i) => (
          <div
            key={title}
            className={
              'step row ' +
              (i < done
                ? 'done'
                : i === done && (!file || g.busy || fromJson || phase === 'timeout')
                  ? 'current'
                  : '')
            }
          >
            <div className="bubble">
              {i < done ? <Check size={20} strokeWidth={2.6} /> : <Icon size={19} />}
            </div>
            <div>
              <b>{title}</b>
              <p>{detail}</p>
            </div>
          </div>
        ))}
      </div>
      <div className="tip card">
        <h3 className="row">
          <Lightbulb size={20} />
          Mẹo ôn tập
        </h3>
        <p>
          {fromJson
            ? 'Đánh dấu câu bạn còn phân vân để xem lại trước khi nộp bài.'
            : 'Chọn chủ đề trong phần nâng cao để ôn kỹ những phần bạn hay nhầm.'}
        </p>
        <img className="books" src={books} alt="" />
      </div>
    </aside>
  )
}

function Advanced({ generation: g }) {
  const { options, change, fromJson } = g
  const { provider, focusTopics, customPrompt } = options
  return (
    <div className="more">
      <div className="row advanced advanced-static">
        <Settings2 size={20} />
        <b>Tùy chọn nâng cao</b>
        <span className="right">
          <span className="long">{providers[provider]}</span>
          <span className="short">{fromJson ? 'JSON' : providers[provider].split(' ')[0]}</span>
        </span>
      </div>
      <div className="fields">
        {!fromJson && (
          <label>
            <span className="label">Chủ đề tập trung</span>
            <input
              className="sample-input"
              placeholder="Ví dụ: Mô hình phát triển phần mềm"
              maxLength={500}
              value={focusTopics}
              onChange={(e) => change({ focusTopics: e.target.value })}
            />
          </label>
        )}
        <label>
          <span className="label">Nguồn tạo câu hỏi</span>
          <select
            className="sample-input"
            value={provider}
            onChange={(e) => change({ provider: e.target.value })}
          >
            {Object.entries(providers).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!fromJson && (
        <label className="sample-area">
          <span className="label">Yêu cầu riêng</span>
          <textarea
            className="sample-input"
            rows={2}
            maxLength={2000}
            placeholder="Ví dụ: Ưu tiên câu hỏi so sánh mô hình thác nước với Agile."
            value={customPrompt}
            onChange={(e) => change({ customPrompt: e.target.value })}
          />
        </label>
      )}
    </div>
  )
}

function Settings({ g }) {
  const {
    options: { questionCount, difficulty },
    change,
  } = g
  const presets = [5, 10, 20, 40]
  const [custom, setCustom] = useState(!presets.includes(questionCount))
  return (
    <>
      <h2>
        <span className="badge">
          <SlidersHorizontal size={22} />
        </span>
        Thiết lập câu hỏi
      </h2>
      <div className="fields">
        <div>
          <div className="label">Số câu hỏi</div>
          <div className="nums">
            {presets.map((n) => (
              <button
                key={n}
                aria-pressed={!custom && questionCount === n}
                className={!custom && n === questionCount ? 'chosen' : ''}
                onClick={() => {
                  change({ questionCount: n })
                  setCustom(false)
                }}
              >
                {n}
              </button>
            ))}
            <button
              aria-pressed={custom}
              className={custom ? 'chosen' : ''}
              onClick={() => setCustom(true)}
            >
              Khác
            </button>
          </div>
          {custom && (
            <label className="custom-count">
              Số câu từ 5 đến 40
              <input
                type="number"
                min={5}
                max={40}
                value={questionCount}
                onChange={(e) =>
                  change({ questionCount: e.target.value === '' ? '' : Number(e.target.value) })
                }
              />
            </label>
          )}
        </div>
        <label>
          <span className="label">Độ khó</span>
          <span className="select">
            <ChartNoAxesColumnIncreasing size={19} strokeWidth={2.3} />
            <select value={difficulty} onChange={(e) => change({ difficulty: e.target.value })}>
              <option value="progressive">Tăng dần từ dễ đến khó</option>
              <option value="easy">Dễ</option>
              <option value="medium">Trung bình</option>
              <option value="hard">Khó</option>
            </select>
            <ChevronDown size={17} />
          </span>
        </label>
      </div>
    </>
  )
}

export default function GeneratePage({ generation: g, onOpen, session, submitted }) {
  const { busy, status, elapsedSec, reading, fromJson, file, saved, options } = g
  const [confirm, setConfirm] = useState(false)
  const selected = fromJson ? saved : file
  const ready = status.phase === 'ready' && Boolean(session)
  const resume = status.phase === 'timeout'
  const doneDuration = formatDurationMs(status.durationMs)
  const label = busy
    ? reading
      ? 'Đang đọc tệp…'
      : 'Đang tạo ' + options.questionCount + ' câu hỏi… (' + formatElapsed(elapsedSec) + ')'
    : ready
      ? submitted
        ? 'Xem kết quả'
        : 'Vào làm bài'
      : resume
        ? 'Tiếp tục theo dõi'
        : fromJson
          ? 'Mở bộ câu hỏi'
          : 'Tạo ' + (options.questionCount || '') + ' câu hỏi'
  function start() {
    if (ready) onOpen()
    else if (session && !submitted && !resume) setConfirm(true)
    else g.start(resume)
  }
  return (
    <>
      <section className="hero intro">
        <div>
          <h1>
            Tạo bộ câu hỏi <em>bằng AI</em>
          </h1>
          <p>Biến tài liệu học tập thành bài trắc nghiệm chỉ trong vài bước.</p>
        </div>
        <img className="plane" src={plane} alt="" />
      </section>
      <div className="grid">
        <article className={'card builder' + (busy && !reading ? ' busy' : '')}>
          <fieldset disabled={busy}>
            <FileArea generation={g} />
            <hr />
            {!fromJson && <Settings g={g} />}
            <Advanced generation={g} />
          </fieldset>
          {status.error && (
            <div className="alert" role="alert">
              {status.error}
            </div>
          )}
          {resume && !status.error && (
            <p className="notice">
              Đã hết thời gian chờ. Bạn có thể tiếp tục theo dõi tác vụ này mà không cần tạo đề mới.
            </p>
          )}
          {ready && (
            <p className="notice" role="status">
              Đã sẵn sàng · {status.count} câu hỏi
              {doneDuration ? ` (${doneDuration})` : ''}. {status.notice}
            </p>
          )}
          <button
            className={'btn wide ' + (busy ? 'wait' : !selected ? 'idle' : 'primary')}
            disabled={!selected || busy}
            onClick={start}
          >
            {busy ? (
              <LoaderCircle className="spin" size={22} />
            ) : ready || resume || fromJson ? (
              <ArrowRight size={19} />
            ) : (
              <Sparkles size={21} />
            )}
            {label}
          </button>
          {(ready || resume || status.error) && (
            <div className="row more-actions">
              <button
                className="link"
                disabled={busy}
                onClick={() => g.reset()}
              >
                Đặt lại
              </button>
              {ready && !fromJson && (
                <button className="link" onClick={() => (submitted ? g.start() : setConfirm(true))}>
                  Tạo bộ câu hỏi mới
                </button>
              )}
            </div>
          )}
        </article>
        <Progress generation={g} />
      </div>
      <div className="foot">
        <Info size={15} />
        AI có thể mắc lỗi. Hãy đối chiếu đáp án với tài liệu gốc.
      </div>
      {confirm && (
        <Modal title="Thay bộ câu hỏi hiện tại?" onClose={() => setConfirm(false)}>
          <p>Khi mở đề mới, các đáp án và dấu cờ của lượt làm hiện tại sẽ bị xóa.</p>
          <div className="dialog-actions">
            <button className="btn" onClick={() => setConfirm(false)}>
              Quay lại
            </button>
            <button
              className="btn primary"
              onClick={() => {
                setConfirm(false)
                g.start()
              }}
            >
              Tiếp tục
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
