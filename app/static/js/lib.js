// Связь с сервером, общее состояние, маршруты, форматирование.
import { useEffect, useRef, useState } from '/static/vendor/preact-htm.js';

export async function api(path, body, method) {
  const init = { method: method || (body === undefined ? 'GET' : 'POST'), headers: { 'x-app': '1' } };
  if (body !== undefined) { init.body = JSON.stringify(body); init.headers['content-type'] = 'application/json'; }
  let r;
  try { r = await fetch('/api' + path, init); }
  catch { throw new Error('Приложение не отвечает. Проверьте, что оно запущено.'); }
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== '/login') { set({ locked: true }); throw new Error('Нужен пароль'); }
  if (!r.ok) {
    const e = new Error(typeof data.detail === 'string' ? data.detail : 'Проверьте введённые данные');
    e.field = data.field; e.status = r.status;
    throw e;
  }
  return data;
}

// --- состояние ---------------------------------------------------------------
export const state = { boot: null, pulse: null, locked: null, offline: false, path: location.pathname, toasts: [] };
const subs = new Set();
export function set(patch) { Object.assign(state, patch); subs.forEach((f) => f()); }
export function useStore() {
  const [, bump] = useState(0);
  useEffect(() => { const f = () => bump((n) => n + 1); subs.add(f); return () => subs.delete(f); }, []);
  return state;
}

export async function refreshPulse() {
  try { set({ pulse: await api('/pulse'), offline: false }); }
  catch (e) { if (!state.locked) set({ offline: true }); }
}
export async function boot() {
  const s = await api('/session');
  if (s.locked) return set({ locked: true });
  const b = await api('/bootstrap');
  set({ boot: b, locked: false });
  await refreshPulse();
}
setInterval(() => { if (state.boot && !state.locked && !document.hidden) refreshPulse(); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && state.boot && !state.locked) refreshPulse(); });

// Данные экрана: перезагружаются, когда на сервере что-то изменилось.
export function useLive(path) {
  const { pulse } = useStore();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const current = useRef(path);
  current.current = path;
  const load = async () => {
    if (!path) return;
    try { const d = await api(path); if (current.current === path) { setData(d); setError(null); } }
    catch (e) { if (current.current === path) setError(e.message); }
  };
  useEffect(() => { load(); }, [path, pulse?.rev]);
  return [data, load, error, setData];
}

// --- маршруты -------------------------------------------------------------------
export function go(path) { if (path !== location.pathname) history.pushState(null, '', path); set({ path }); }
addEventListener('popstate', () => set({ path: location.pathname }));
document.addEventListener('click', (e) => {
  const a = e.target.closest?.('a[href^="/"]');
  if (!a || a.target || a.hasAttribute('download') || e.metaKey || e.ctrlKey || e.shiftKey || a.getAttribute('href').startsWith('/api')) return;
  e.preventDefault(); go(a.getAttribute('href')); scrollTo(0, 0);
});

// --- уведомления внизу экрана ------------------------------------------------------
let toastId = 0;
export function toast(text, bad = false) {
  const t = { id: ++toastId, text, bad };
  set({ toasts: [...state.toasts, t].slice(-3) });
  setTimeout(() => set({ toasts: state.toasts.filter((x) => x.id !== t.id) }), bad ? 6000 : 3200);
}

// Кнопка с ожиданием: блокируется на время запроса, ошибку показывает внизу.
export function useAction() {
  const [busy, setBusy] = useState(null);
  const run = async (key, fn, done) => {
    if (busy) return;
    setBusy(key);
    try { const r = await fn(); if (done) toast(done); await refreshPulse(); return r; }
    catch (e) { toast(e.message, true); }
    finally { setBusy(null); }
  };
  return [busy, run];
}

// --- форматирование --------------------------------------------------------------------
const TZ = 'Europe/Kyiv';
const nf = new Intl.NumberFormat('ru-RU');
export const num = (n) => nf.format(n ?? 0);
const SIGN = { UAH: '₴', USD: '$', EUR: '€' };
export const money = (n, cur) => `${nf.format(Math.round(n || 0))} ${SIGN[cur || state.boot?.settings.currency || 'UAH']}`;
const dKey = (d) => d.toLocaleDateString('ru-RU', { timeZone: TZ });
export function when(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000), now = new Date(), time = d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', timeZone: TZ });
  if (dKey(d) === dKey(now)) return time;
  if (dKey(d) === dKey(new Date(now - 864e5))) return 'вчера, ' + time;
  return d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short', timeZone: TZ });
}
export function plural(n, one, few, many) {
  const a = Math.abs(n) % 100, b = a % 10;
  return a > 10 && a < 20 ? many : b === 1 ? one : b > 1 && b < 5 ? few : many;
}
export const label = (list, key) => state.boot?.[list]?.find((x) => x.key === key)?.label || '';
export const phone = (p) => (p || '').replace(/^\+380(\d\d)(\d{3})(\d\d)(\d\d)$/, '+380 $1 $2 $3 $4');
export const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return u; } };
export const safeUrl = (u) => (/^https?:\/\//i.test(u || '') ? u : undefined);
export const leadName = (l) => l.name || (l.source === 'google' ? 'Компания с Google Maps' : 'Без названия');

export async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { return false; }
}
