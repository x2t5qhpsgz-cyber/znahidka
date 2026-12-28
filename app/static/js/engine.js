// Управление: поиск, AI-менеджер, остановка всего.
import { html } from '/static/vendor/preact-htm.js';
import { api, plural, set, state, toast, useAction, useStore, when } from './lib.js';

export async function setEngine(patch) {
  const engine = await api('/engine', patch);
  set({ pulse: { ...state.pulse, engine } });
}

export function useEngine() {
  const { pulse } = useStore();
  const [busy, run] = useAction();
  const e = pulse?.engine || {}, err = pulse?.errors || {};
  const c = pulse?.counts || {};
  const search = e.search === 'running' ? { on: true, dot: err.search ? 'err' : 'on', text: pulse.doing.search || 'Запускается' } : e.search === 'paused' ? { dot: 'pause', text: 'На паузе' } : { dot: '', text: 'Остановлен' };
  let ai = { dot: '', text: 'Остановлен' };
  if (e.ai === 'running') {
    const bad = err.ai || err.send;
    ai = { on: true, dot: bad ? 'err' : 'on', text: bad?.message || pulse.doing.ai || 'Запускается' };
    if (!bad && c.scheduled && !pulse.working && pulse.next_start) ai.text = `${c.scheduled} ${plural(c.scheduled, 'сообщение ждёт', 'сообщения ждут', 'сообщений ждут')} начала рабочего времени`;
  }
  return {
    search, ai, busy, e,
    toggleSearch: () => run('search', () => setEngine({ search: search.on ? 'paused' : 'running' }), search.on ? 'Поиск на паузе' : 'Поиск запущен'),
    toggleAi: () => run('ai', () => setEngine({ ai: ai.on ? 'stopped' : 'running' }), ai.on ? 'AI-менеджер остановлен' : 'AI-менеджер запущен'),
    stopAll: () => run('stop', () => setEngine({ search: 'stopped', ai: 'stopped' }), 'Всё остановлено. Ничего не отправляется'),
  };
}
