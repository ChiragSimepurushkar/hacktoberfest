import { parseResponse } from './schema.js';

/**
 * HttpClient — calls the real backend /extract endpoint.
 * @param {File} imageFile
 * @param {AbortSignal} signal
 * @param {string} apiUrl
 */
export async function extractFromApi(imageFile, signal, apiUrl = '') {
  const formData = new FormData();
  formData.append('image', imageFile);

  const response = await fetch(`${apiUrl}/extract`, {
    method: 'POST',
    body: formData,
    signal,
  });

  if (!response.ok) {
    const text = await response.text().catch(() => '');
    throw new Error(`Server returned ${response.status}: ${text || response.statusText}`);
  }

  const raw = await response.json();
  const parsed = parseResponse(raw);

  if (!parsed.ok) throw new Error(parsed.error);
  return parsed.data;
}

/**
 * List saved analyses (most recent first).
 * @param {string} apiUrl
 */
export async function listAnalyses(apiUrl = '') {
  const response = await fetch(`${apiUrl}/analyses`);
  if (!response.ok) throw new Error(`Server returned ${response.status}`);
  const json = await response.json();
  return json.analyses || [];
}

/**
 * Fetch one saved analysis (diagram data + chat transcript) by id.
 * @param {string} id
 * @param {string} apiUrl
 */
export async function fetchAnalysis(id, apiUrl = '') {
  const response = await fetch(`${apiUrl}/analyses/${id}`);
  if (!response.ok) {
    if (response.status === 404) throw new Error('Analysis not found.');
    throw new Error(`Server returned ${response.status}`);
  }
  return response.json();
}

/**
 * Delete a saved analysis.
 * @param {string} id
 * @param {string} apiUrl
 */
export async function deleteAnalysis(id, apiUrl = '') {
  const response = await fetch(`${apiUrl}/analyses/${id}`, { method: 'DELETE' });
  if (!response.ok) throw new Error(`Server returned ${response.status}`);
  return response.json();
}

/**
 * Check backend health.
 * @param {string} apiUrl
 * @returns {'online' | 'warming' | 'offline'}
 */
export async function checkHealth(apiUrl = '') {
  try {
    const controller = new AbortController();
    const id = setTimeout(() => controller.abort(), 5000);
    const res = await fetch(`${apiUrl}/health`, { signal: controller.signal });
    clearTimeout(id);
    return res.ok ? 'online' : 'offline';
  } catch (e) {
    if (e.name === 'AbortError') return 'warming';
    return 'offline';
  }
}
