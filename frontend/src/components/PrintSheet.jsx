import { LETTERS, formatOptionText } from '../quizUtils'
import '../print.css'
export default function PrintSheet({ quiz, filename, printMode, printDate }) {
  const totalQuestions = quiz.questions.length
  return (
    <section className="print-sheet" aria-label="Bản in bộ câu hỏi">
      <div className="print-header">
        <div className="print-title-block">
          <h1>
            {printMode === 'answer-key'
              ? 'BÀI TRẮC NGHIỆM & ĐÁP ÁN CHI TIẾT'
              : 'BÀI KIỂM TRA TRẮC NGHIỆM'}
          </h1>
          <p>
            {filename || 'Bộ câu hỏi ôn tập'} · {totalQuestions} câu hỏi
            {printDate ? ` · Xuất ngày ${printDate}` : ''}
          </p>
        </div>

        {printMode === 'student' && (
          <div className="print-student-fields">
            <span>Họ và tên: ........................................................</span>
            <span>Lớp / MSSV: ........................................</span>
          </div>
        )}
      </div>

      {printMode === 'answer-key' && quiz.topic_summary && (
        <div className="print-summary">
          <strong>Nội dung trọng tâm: </strong>
          <span>{quiz.topic_summary}</span>
        </div>
      )}

      <ol className="print-questions">
        {quiz.questions.map((question, index) => (
          <li key={index} className="print-question-item">
            <p className="print-stem">
              <strong>Câu {index + 1}.</strong> {question.question}
            </p>

            <ul className="print-options">
              {question.options.map((option, optionIndex) => {
                const letter = LETTERS[optionIndex]
                const isCorrect = printMode === 'answer-key' && letter === question.correct_answer

                return (
                  <li key={letter} className={`print-option${isCorrect ? ' is-correct' : ''}`}>
                    <strong>{letter}.</strong> {formatOptionText(option, letter)}
                    {isCorrect && ' (Đáp án đúng)'}
                  </li>
                )
              })}
            </ul>

            {printMode === 'answer-key' && (
              <div className="print-explanation">
                <strong>Đáp án đúng: {question.correct_answer}.</strong>{' '}
                {question.explanation || 'Chưa có lời giải chi tiết.'}
              </div>
            )}
          </li>
        ))}
      </ol>

      {printMode === 'answer-key' && (
        <div className="print-answer-table">
          <strong>Bảng đáp án nhanh:</strong>
          <div className="print-answer-grid">
            {quiz.questions.map((question, index) => (
              <span key={index}>
                Câu {index + 1}: <strong>{question.correct_answer}</strong>
              </span>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
