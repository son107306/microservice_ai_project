
const API_BASE = '/api/v1';

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, options);

  const data = await response.json().catch((error) => {
    options.signal?.throwIfAborted();

    if (!response.ok) {
      return null;
    }

    throw new Error(`Không đọc được phản hồi JSON (HTTP ${response.status}).`, { cause: error });
  });

  if (!response.ok) {
    const detail = data?.detail;
    let message = typeof detail === 'string' ? detail.trim() : '';

    if (Array.isArray(detail)) {
      message = detail
        .map((issue) => issue?.msg)
        .filter((text) => typeof text === 'string' && text.trim())
        .join(', ');
    }

    throw new Error(message || `HTTP ${response.status}`);
  }

  return data;
}


export async function uploadDocument(file, signal) {
  const formData = new FormData();

  formData.append('file', file);

  return request('/documents/upload', {
    method: 'POST',
    body: formData,
    signal,
  });
}



export async function createJob(
  documentId,
  questionCount,
  options = {}
) {
  const {
    difficulty = 'progressive',
    focusTopics = '',
    customPrompt = '',
    provider = 'mock',
    signal,
  } = options;

  const modelName = provider === 'gemini' ? 'gemini-3.5-flash-lite' : 'mock-llm';

  const params = new URLSearchParams({
    document_id: documentId,
    provider,
    model_name: modelName,
    question_count: String(questionCount),
    difficulty,
  });
  if (focusTopics.trim()) {
    params.set('focus_topics', focusTopics.trim());
  }

  if (customPrompt.trim()) {
    params.set('custom_prompt', customPrompt.trim());
  }

  return request(`/jobs?${params.toString()}`, {
    method: 'POST',
    signal,
  });
}


export async function getJob(jobId, signal) {
  return request(`/jobs/${encodeURIComponent(jobId)}`, { signal });
}

export async function getQuiz(quizId, signal) {
  return request(`/quizzes/${encodeURIComponent(quizId)}`, { signal });
}
