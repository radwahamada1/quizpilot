// Turning whatever a beginner pastes into a key, and Google's errors into plain advice.

import { t } from './i18n.js';

export const KEY_PAGE = 'https://aistudio.google.com/apikey';

// Copying from a web page or chat often brings spaces, line breaks, quotes or a "NAME=" prefix along.
export function cleanKey(raw) {
  let s = String(raw ?? '').trim();
  const named = s.match(/^[\w -]*?(?:key|token)[\w-]*\s*[:=]\s*(.+)$/is);
  if (named) s = named[1];
  s = s.replace(/^["'`“”‘’]+|["'`“”‘’;,]+$/g, '').replace(/\s+/g, '');
  if (!s) return { key: '', problem: t('key.empty') };
  if (/^sk-ant-/i.test(s)) return { key: s, problem: t('key.claude') };
  if (/^sk-/i.test(s)) return { key: s, problem: t('key.openai') };
  if (/^AIza/.test(s) && s.length < 39) return { key: s, problem: t('key.cut') };
  return { key: s, problem: null };  // other shapes go to Google to decide; key formats change
}

export const masked = (key) => (key.length > 8 ? `…${key.slice(-4)}` : '…');

// kind 'key' means the saved key itself needs fixing, so the panel sends the user back to setup.
export function apiProblem(status, message = '') {
  const m = String(message);
  if (status === 0) return { kind: 'net', text: t('api.net') };
  if (status === -1) return { kind: 'net', text: t('api.timeout') };
  if (/location is not supported|not (?:available|supported) in your (?:country|region)/i.test(m))
    return { kind: 'region', text: t('api.region') };
  if (/expired|revoked|leaked|deleted/i.test(m) && /key/i.test(m))
    return { kind: 'key', text: t('api.off') };
  if (status === 400 && /api.?key|API_KEY_INVALID/i.test(m))
    return { kind: 'key', text: t('api.invalid') };
  if (status === 403 && /has not been used|is disabled|SERVICE_DISABLED|not enabled/i.test(m))
    return { kind: 'key', text: t('api.disabled') };
  if (status === 401 || status === 403)
    return { kind: 'key', text: t('api.refused') };
  if (status === 429)
    return { kind: 'limit', text: t('api.limit') };
  if (status >= 500)
    return { kind: 'net', text: t('api.server') };
  return { kind: 'other', text: t('api.other', { status, message: m }) };
}
