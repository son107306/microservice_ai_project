const API_BASE = '/api/v1';
const AUTH_TOKEN_KEY = 'quizgen_auth_token';

const PROVIDER_MODELS = new Map([
  ['mock', 'mock-llm'],
  ['deepseek', 'deepseek-v4.1-flash-1017'],
  ['gemini', 'gemini-4-hydrogen'],
]);

export function getAuthToken() {
  try {
    return window.localStorage.getItem(AUTH_TOKEN_KEY) || '';
  } catch {
    return '';
  }
}

export function setAuthToken(token) {
  try {
    if (token) {
      window.localStorage.setItem(AUTH_TOKEN_KEY, token);
    } else {
      window.localStorage.removeItem(AUTH_TOKEN_KEY);
    }
  } catch {
    // Ignore storage quota / privacy mode errors.
  }
}

export function clearAuthToken() {
  setAuthToken('');
}

async function request(path, options = {}) {
  const { skipAuth = false, headers: customHeaders, ...fetchOptions } = options;
  const headers = new Headers(customHeaders || {});

  if (!skipAuth) {
    const token = getAuthToken();
    if (token && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${token}`);
    }
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...fetchOptions,
    headers,
  });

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

    const err = new Error(message || `HTTP ${response.status}`);
    err.status = response.status;
    throw err;
  }

  return data;
}

// ===== AUTHENTICATION =====

export async function registerUser({ fullName, email, password }) {
  return request('/auth/register', {
    method: 'POST',
    skipAuth: true,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      full_name: fullName,
      email,
      password,
    }),
  });
}

export async function loginUser({ email, password }) {
  return request('/auth/login', {
    method: 'POST',
    skipAuth: true,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
}

export async function getCurrentUser(signal) {
  return request('/auth/me', { signal });
}

// ===== DOCUMENTS, JOBS & QUIZZES =====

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

  const modelName = PROVIDER_MODELS.get(provider) ?? PROVIDER_MODELS.get('mock');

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

export async function listQuizzes({ query = '', limit = 30, signal } = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (query.trim()) {
    params.set('q', query.trim());
  }
  return request(`/quizzes?${params.toString()}`, { signal });
}

export async function deleteQuiz(quizId) {
  return request(`/quizzes/${encodeURIComponent(quizId)}`, {
    method: 'DELETE',
  });
}
