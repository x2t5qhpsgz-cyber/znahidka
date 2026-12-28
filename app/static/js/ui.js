// Общие элементы интерфейса.
import { html, useEffect, useRef, useState } from '/static/vendor/preact-htm.js';
import { label, state } from './lib.js';

const P = {
  home: 'M4 11.5 12 5l8 6.5M6 10v9h12v-9M10 19v-5h4v5', users: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM2.5 20c.4-3.6 3-5.5 6.5-5.5s6.1 1.9 6.5 5.5M16 4.3a3.5 3.5 0 0 1 0 6.4M18 14.8c2 .7 3.2 2.5 3.5 5.2',
  check: 'm5 12.5 4.5 4.5L19 7.5', inbox: 'M4 13.5 6.5 5h11L20 13.5V19H4v-5.5ZM4 13.5h4.5l1.2 2.5h4.6l1.2-2.5H20',
  chat: 'M20 11.5c0 4-3.6 7-8 7-1.2 0-2.4-.2-3.4-.6L4 19.5l1.3-3.7C4.5 14.6 4 13.1 4 11.5c0-4 3.6-7 8-7s8 3 8 7Z',
  gear: 'M12 15.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4ZM19.3 13.5l1.5 1.2-1.8 3.1-1.8-.7a7.3 7.3 0 0 1-2 1.2L14.9 20h-3.7l-.4-1.8a7.3 7.3 0 0 1-2-1.2l-1.8.7-1.8-3.1 1.5-1.2a7.4 7.4 0 0 1 0-2.9L5.2 9.3 7 6.2l1.8.7a7.3 7.3 0 0 1 2-1.2L11.2 4h3.7l.3 1.7a7.3 7.3 0 0 1 2 1.2l1.8-.7 1.8 3.1-1.5 1.2c.2 1 .2 2 0 3Z',
  plug: 'M9 3v5M15 3v5M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0V8ZM12 17v4', search: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM15.5 15.5 20 20',
  bell: 'M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.5 1.5H5l1.5-1.5ZM10 20.5h4', x: 'M6 6l12 12M18 6 6 18', plus: 'M12 5v14M5 12h14', trash: 'M5 7h14M10 7V4.5h4V7M7 7l.8 12.5h8.4L17 7M10.5 10.5v5.5M13.5 10.5v5.5',
  mail: 'M4 6h16v12H4V6ZM4.5 6.5 12 13l7.5-6.5', phone: 'M6 4h3.5l1.5 4.5-2 1.5a10 10 0 0 0 5 5l1.5-2 4.5 1.5V18a2 2 0 0 1-2.2 2A15.5 15.5 0 0 1 4 6.2 2 2 0 0 1 6 4Z',
  insta: 'M8 4h8a4 4 0 0 1 4 4v8a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4V8a4 4 0 0 1 4-4ZM12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM16.8 7.2h.01', face: 'M14 21v-7.5h2.7l.5-3H14V8.7c0-1 .4-1.7 1.8-1.7h1.5V4.3c-.6-.1-1.4-.2-2.2-.2-2.5 0-4.1 1.5-4.1 4.2v2.2H8.2v3H11V21',
  plane: 'M20.5 4 3.5 10.8l5.5 2.2M20.5 4 17 19.5l-8-6.5M20.5 4 9 13v6l3-3.7', globe: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM3.5 12h17M12 3.5c2.3 2.3 3.5 5.2 3.5 8.5s-1.2 6.2-3.5 8.5c-2.3-2.3-3.5-5.2-3.5-8.5S9.7 5.8 12 3.5Z',
  warn: 'M12 4 2.8 19.5h18.4L12 4ZM12 10v4.5M12 17v.01', info: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM12 11v5M12 8v.01', minus: 'M6 12h12', spark: 'M12 3.5 13.9 9l5.6 2-5.6 2L12 18.5 10.1 13l-5.6-2 5.6-2L12 3.5ZM19 16.5v4M17 18.5h4',
  pause: 'M9 6v12M15 6v12', play: 'M8 5.5v13l10.5-6.5L8 5.5Z', stop: 'M7 7h10v10H7z', moon: 'M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10Z', sun: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 3v1.5M12 19.5V21M3 12h1.5M19.5 12H21M5.6 5.6l1.1 1.1M17.3 17.3l1.1 1.1M5.6 18.4l1.1-1.1M17.3 6.7l1.1-1.1',
  copy: 'M9 9h10v11H9V9ZM15 9V4.5H5V15h4', out: 'M13 5h6v6M19 5l-8.5 8.5M10 6H5v13h13v-5', back: 'M14.5 5 8 12l6.5 7', next: 'M9.5 5 16 12l-6.5 7', edit: 'm5 19 .8-4L16 4.8a1.8 1.8 0 0 1 2.6 0l.6.6a1.8 1.8 0 0 1 0 2.6L9 18.2 5 19Z',
  star: 'm12 4 2.4 5.2 5.6.7-4.1 3.9 1 5.7-4.9-2.8-4.9 2.8 1-5.7L4 9.9l5.6-.7L12 4Z', deal: 'm5 12.5 4 4 10.5-10.5M12.5 16.5l1 .5L20 10', lock: 'M6 11h12v9H6v-9ZM8.5 11V8a3.5 3.5 0 0 1 7 0v3', pin: 'M12 21s6.5-5.7 6.5-11a6.5 6.5 0 0 0-13 0c0 5.3 6.5 11 6.5 11ZM12 12.3a2.3 2.3 0 1 0 0-4.6 2.3 2.3 0 0 0 0 4.6Z', db: 'M12 9c4 0 7-1.1 7-2.5S16 4 12 4 5 5.1 5 6.5 8 9 12 9ZM5 6.5v11C5 18.9 8 20 12 20s7-1.1 7-2.5v-11M5 12c0 1.4 3 2.5 7 2.5s7-1.1 7-2.5', more: 'M6 12h.01M12 12h.01M18 12h.01', redo: 'M19 12a7 7 0 1 1-2.2-5.1L19 9M19 4.5V9h-4.5',
};
export const Icon = ({ n }) => html`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d=${P[n] || P.info} /></svg>`;

export const Btn = ({ busy, icon, children, kind = '', disabled, ...rest }) =>
  html`<button type="button" class=${'btn ' + kind} disabled=${disabled || busy} ...${rest}>${busy ? html`<span class="spin" />` : icon && html`<${Icon} n=${icon} />`}${children}</button>`;

export const Switch = ({ on, onChange, title, disabled }) =>
  html`<button type="button" role="switch" class="switch" aria-checked=${String(!!on)} aria-label=${title} disabled=${disabled} onClick=${() => onChange(!on)} />`;

export const Seg = ({ items, value, onChange, title }) =>
  html`<div class="seg" role="group" aria-label=${title}>${items.map(([k, l]) => html`<button type="button" key=${k} aria-pressed=${String(k === value)} onClick=${() => onChange(k)}>${l}</button>`)}</div>`;

export const Select = ({ value, onChange, options, empty, title, ...rest }) =>
  html`<select class="input" value=${value} aria-label=${title} onChange=${(e) => onChange(e.target.value)} ...${rest}>
    ${empty !== undefined && html`<option value="" selected=${!value}>${empty}</option>`}
    ${options.map((o) => html`<option key=${o.key} value=${o.key} selected=${o.key === value}>${o.label}</option>`)}</select>`;

export const Field = ({ label: l, hint, error, children }) => html`<label class="field"><span>${l}</span>${children}${error ? html`<span class="err">${error}</span>` : hint && html`<span class="hint">${hint}</span>`}</label>`;

export const Note = ({ kind = '', icon = 'info', children }) => html`<div class=${'note ' + kind}><${Icon} n=${icon} /><div class="grow">${children}</div></div>`;

const STATUS = { new: ['', 'plus'], first_sent: ['blue', 'plane'], waiting: ['', 'more'], negotiating: ['violet', 'chat'], interested: ['good', 'star'], declined: ['bad', 'x'], won: ['good', 'deal'] };
export const StatusBadge = ({ s }) => html`<span class=${'badge ' + STATUS[s][0]}><${Icon} n=${STATUS[s][1]} />${label('statuses', s)}</span>`;
const SITE = { none: ['blue', 'globe'], social: ['blue', 'insta'], dead: ['bad', 'x'], outdated: ['warn', 'warn'], ok: ['good', 'check'], unknown: ['', 'info'] };
export const SiteBadge = ({ s, verified = 1 }) => html`<span class=${'badge ' + SITE[s][0]} title=${verified ? '' : 'По данным источника, ещё не проверено'}><${Icon} n=${SITE[s][1]} />${label('sites', s)}${verified ? '' : '?'}</span>`;

export const CH_ICON = { email: 'mail', telegram: 'plane', instagram: 'insta', facebook: 'face', viber: 'phone', whatsapp: 'phone', olx: 'out' };

export const Empty = ({ icon, title, children }) => html`<div class="empty"><${Icon} n=${icon} /><h2>${title}</h2>${children}</div>`;
export const Loading = () => html`<div class="empty" role="status"><span class="spin" /><span class="sr">Загрузка</span></div>`;

// Панель и окно на <dialog>: фокус, Escape и блокировку фона делает браузер.
export function Dialog({ kind = 'modal', onClose, title, children }) {
  const ref = useRef();
  const close = () => {
    const d = ref.current;
    if (!d || d.classList.contains('closing')) return;
    d.classList.add('closing');
    setTimeout(() => { d.close(); onClose(); }, 210);
  };
  useEffect(() => { ref.current.showModal(); document.body.style.overflow = 'hidden'; return () => { document.body.style.overflow = ''; }; }, []);
  const down = useRef(false);
  return html`<dialog ref=${ref} class=${kind} aria-label=${title} onCancel=${(e) => { e.preventDefault(); close(); }}
    onPointerDown=${(e) => { down.current = e.target === ref.current; }} onClick=${(e) => { if (e.target === ref.current && down.current) close(); }}>
    <div class="inner">${typeof children === 'function' ? children(close) : children}</div></dialog>`;
}

export function Confirm({ title, text, action, onYes, onClose, children }) {
  return html`<${Dialog} title=${title} onClose=${onClose}>${(close) => html`<h2>${title}</h2><p class="muted">${text}</p>${children}
    <div class="row wrap" style="justify-content:flex-end"><${Btn} onClick=${close}>Отмена<//><${Btn} kind="danger solid" onClick=${() => { onYes(); close(); }}>${action}<//></div>`}<//>`;
}

const CHECK_LABEL = { spelling: 'Орфография', grammar: 'Грамматика', punctuation: 'Пунктуация', logic: 'Логика', naturalness: 'Естественность', policy: 'Правила' };
const CHECK_KIND = { pass: ['good', 'check'], warn: ['warn', 'warn'], fail: ['bad', 'x'], skipped: ['', 'minus'] };
export function Quality({ q, brief }) {
  const [open, setOpen] = useState(false);
  if (!q?.checks) return null;
  const errors = q.issues.filter((i) => i.level === 'error'), warns = q.issues.filter((i) => i.level !== 'error');
  const skipped = Object.values(q.checks).includes('skipped');
  return html`<div class="stack" style="gap:10px">
    <div class="checks" aria-label="Результат проверки">${Object.entries(q.checks).map(([k, v]) => html`<span key=${k} class=${'badge ' + CHECK_KIND[v][0]} title=${v === 'skipped' ? 'Проверяет Claude, он не подключён' : ''}><${Icon} n=${CHECK_KIND[v][1]} />${CHECK_LABEL[k]}${v === 'skipped' ? ': без AI' : ''}</span>`)}</div>
    ${errors.length > 0 && html`<ul class="issues">${errors.map((i) => html`<${Issue} i=${i} />`)}</ul>`}
    ${(warns.length > 0 || q.fixed?.length > 0) && html`<div><button type="button" class="tiny muted" style="text-decoration:underline" onClick=${() => setOpen(!open)}>${open ? 'Скрыть подробности' : `Подробности: ${[warns.length && `замечаний ${warns.length}`, q.fixed?.length && `исправлено ${q.fixed.length}`].filter(Boolean).join(', ')}`}</button>
      ${open && html`<ul class="issues" style="margin-top:8px">${warns.map((i) => html`<${Issue} i=${i} />`)}${q.fixed.map((i) => html`<${Issue} i=${i} fixed />`)}</ul>`}</div>`}
    ${skipped && !brief && errors.length === 0 && html`<p class="hint">Грамматику и логику проверяет Claude. Пока он не подключён, прочитайте текст сами.</p>`}
  </div>`;
}
const Issue = ({ i, fixed }) => html`<li><span class=${'badge ' + (fixed ? 'good' : i.level === 'error' ? 'bad' : 'warn')}>${fixed ? 'Исправлено' : CHECK_LABEL[i.check]}</span><span>${i.fragment && html`<q lang="uk">${i.fragment}</q>: `}${i.message}${i.suggestion && html` → <b lang="uk">${i.suggestion}</b>`}</span></li>`;

export const Meter = ({ v }) => html`<span class="meter num"><span class="bar"><i style=${`width:${v}%`} /></span>${v}</span>`;
export const cur = () => ({ UAH: '₴', USD: '$', EUR: '€' }[state.boot.settings.currency]);
