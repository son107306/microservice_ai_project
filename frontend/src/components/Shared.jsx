import { useEffect, useRef } from 'react'
import { X } from 'lucide-react'

export function Modal({ title, onClose, busy = false, children }) {
  const ref = useRef(null)
  useEffect(() => {
    const dialog = ref.current
    if (!dialog.open) dialog.showModal()
    return () => {
      if (dialog.open) dialog.close()
    }
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby="dialog-heading"
      onCancel={(e) => {
        if (busy) {
          e.preventDefault()
          return
        }
        onClose()
      }}
      onClick={(e) => {
        if (!busy && e.target === e.currentTarget) onClose()
      }}
    >
      <div className="modal-inner">
        <div className="row split">
          <h2 id="dialog-heading">{title}</h2>
          <button
            type="button"
            className="close"
            aria-label="Đóng"
            disabled={busy}
            onClick={onClose}
          >
            <X size={20} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}

export function Track({ value, total }) {
  return (
    <div className="track" aria-hidden="true">
      <div style={{ width: (100 * value) / total + '%' }} />
    </div>
  )
}
