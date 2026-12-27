import { useState } from 'react'
import { Eye, EyeOff, LoaderCircle } from 'lucide-react'
import { loginUser, registerUser, setAuthToken } from '../services/api'
import { Modal } from './Shared'

function readableAuthError(err) {
  const raw = err instanceof Error ? err.message.trim() : ''
  if (/failed to fetch|networkerror|load failed/i.test(raw)) {
    return 'Không kết nối được tới máy chủ xác thực. Hãy kiểm tra các dịch vụ rồi thử lại.'
  }
  return raw.slice(0, 180) || 'Đã xảy ra lỗi. Vui lòng thử lại.'
}

export default function AuthModal({ initialMode = 'login', onClose, onSuccess }) {
  const [mode, setMode] = useState(initialMode)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  function switchMode(nextMode) {
    if (submitting || nextMode === mode) return
    setMode(nextMode)
    setError('')
    setPassword('')
    setConfirmPassword('')
    setShowPassword(false)
    setShowConfirm(false)
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (submitting) return

    const trimmedEmail = email.trim()
    if (!trimmedEmail) {
      setError('Vui lòng nhập email.')
      return
    }
    if (password.length < 6) {
      setError('Mật khẩu cần ít nhất 6 ký tự.')
      return
    }
    if (mode === 'register') {
      if (fullName.trim().length < 2) {
        setError('Họ và tên cần ít nhất 2 ký tự.')
        return
      }
      if (password !== confirmPassword) {
        setError('Mật khẩu xác nhận không khớp.')
        return
      }
    }

    setSubmitting(true)
    setError('')
    try {
      const response =
        mode === 'register'
          ? await registerUser({
              fullName: fullName.trim(),
              email: trimmedEmail,
              password,
            })
          : await loginUser({ email: trimmedEmail, password })

      setAuthToken(response.access_token)
      onSuccess(response.user)
    } catch (err) {
      setError(readableAuthError(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      title={mode === 'login' ? 'Đăng nhập QuizGen' : 'Đăng ký tài khoản'}
      onClose={onClose}
      busy={submitting}
    >
      <p className="auth-sub">
        {mode === 'login'
          ? 'Đăng nhập để đồng bộ và xem lại toàn bộ lịch sử bộ câu hỏi của bạn.'
          : 'Tạo tài khoản để tự động lưu lịch sử đề, làm lại và xuất PDF bất cứ lúc nào.'}
      </p>

      <div className="auth-switch" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'login'}
          className={mode === 'login' ? 'active' : ''}
          disabled={submitting}
          onClick={() => switchMode('login')}
        >
          Đăng nhập
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'register'}
          className={mode === 'register' ? 'active' : ''}
          disabled={submitting}
          onClick={() => switchMode('register')}
        >
          Đăng ký
        </button>
      </div>

      <form className="auth-form" onSubmit={handleSubmit}>
        {mode === 'register' && (
          <label className="auth-field">
            <span className="label">Họ và tên</span>
            <input
              type="text"
              className="sample-input"
              required
              maxLength={120}
              autoComplete="name"
              placeholder="Ví dụ: Nguyễn Văn Sơn"
              disabled={submitting}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          </label>
        )}

        <label className="auth-field">
          <span className="label">Email</span>
          <input
            type="email"
            className="sample-input"
            required
            autoComplete="email"
            placeholder="sinhvien@hust.edu.vn"
            disabled={submitting}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>

        <label className="auth-field">
          <span className="label">Mật khẩu</span>
          <span className="password-wrap">
            <input
              type={showPassword ? 'text' : 'password'}
              className="sample-input"
              required
              minLength={6}
              maxLength={128}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              placeholder="Ít nhất 6 ký tự"
              disabled={submitting}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button
              type="button"
              className="eye-btn"
              disabled={submitting}
              aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
              aria-pressed={showPassword}
              onClick={() => setShowPassword((prev) => !prev)}
            >
              {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
              <span>{showPassword ? 'Ẩn' : 'Hiện'}</span>
            </button>
          </span>
        </label>

        {mode === 'register' && (
          <label className="auth-field">
            <span className="label">Xác nhận mật khẩu</span>
            <span className="password-wrap">
              <input
                type={showConfirm ? 'text' : 'password'}
                className="sample-input"
                required
                minLength={6}
                maxLength={128}
                autoComplete="new-password"
                placeholder="Nhập lại mật khẩu"
                disabled={submitting}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
              />
              <button
                type="button"
                className="eye-btn"
                disabled={submitting}
                aria-label={showConfirm ? 'Ẩn mật khẩu xác nhận' : 'Hiện mật khẩu xác nhận'}
                aria-pressed={showConfirm}
                onClick={() => setShowConfirm((prev) => !prev)}
              >
                {showConfirm ? <EyeOff size={17} /> : <Eye size={17} />}
                <span>{showConfirm ? 'Ẩn' : 'Hiện'}</span>
              </button>
            </span>
          </label>
        )}

        {error && (
          <div className="alert auth-alert" role="alert">
            {error}
          </div>
        )}

        <button type="submit" className="btn primary wide auth-submit" disabled={submitting}>
          {submitting ? (
            <>
              <LoaderCircle className="spin" size={18} />
              Đang xử lý…
            </>
          ) : mode === 'login' ? (
            'Đăng nhập'
          ) : (
            'Tạo tài khoản'
          )}
        </button>
      </form>
    </Modal>
  )
}
