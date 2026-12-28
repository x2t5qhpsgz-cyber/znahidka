import { html, render, useEffect, useState } from '/static/vendor/preact-htm.js';
import { api, boot, go, set, state, useAction, useLive, useStore, when } from './lib.js';
import { Btn, Dialog, Icon, Switch } from './ui.js';
import { useEngine } from './engine.js';
import { Dashboard } from './views/dashboard.js';
import { Clients } from './views/clients.js';
import { Queue } from './views/queue.js';
import { Chats } from './views/chats.js';
import { SettingsView } from './views/settings.js';
import { Connections } from './views/connections.js';

const NAV = [['/', 'home', 'Обзор', Dashboard], ['/clients', 'users', 'Клиенты', Clients], ['/queue', 'inbox', 'Одобрение', Queue], ['/chats', 'chat', 'Диалоги', Chats], ['/settings', 'gear', 'Настройки', SettingsView], ['/connections', 'plug', 'Подключения', Connections]];

function theme() {
  const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  return dark ? 'dark' : 'light';
}
function ThemeBtn() {
  const [t, setT] = useState(theme());
  const flip = () => { const next = t === 'dark' ? 'light' : 'dark'; document.documentElement.dataset.theme = next; try { localStorage.setItem('theme', next); } catch {} setT(next); };
  return html`<button type="button" class="iconbtn" onClick=${flip} aria-label=${t === 'dark' ? 'Светлая тема' : 'Тёмная тема'} title=${t === 'dark' ? 'Светлая тема' : 'Тёмная тема'}><${Icon} n=${t === 'dark' ? 'sun' : 'moon'} /></button>`;
}

function EngineLines() {
  const g = useEngine();
  return html`<div class="line"><span class=${'dot ' + g.search.dot} /><div class="grow"><h3>Поиск</h3><p class="tiny muted cut" title=${g.search.text}>${g.search.text}</p></div><${Switch} on=${g.search.on} title="Поиск клиентов" disabled=${g.busy} onChange=${g.toggleSearch} /></div>
    <div class="line"><span class=${'dot ' + g.ai.dot} /><div class="grow"><h3>AI-менеджер</h3><p class="tiny muted cut" title=${g.ai.text}>${g.ai.text}</p></div><${Switch} on=${g.ai.on} title="AI-менеджер" disabled=${g.busy} onChange=${g.toggleAi} /></div>
    ${(g.search.on || g.ai.on) && html`<button type="button" class="stop" onClick=${g.stopAll}>Остановить всё</button>`}`;
}

const KIND = { reply: 'chat', interested: 'star', human: 'warn', error: 'warn' };
function Bell() {
  const { pulse } = useStore();
  const [open, setOpen] = useState(false);
  const n = pulse?.counts.unread;
  return html`<button type="button" class="iconbtn bell" aria-label=${n ? `Уведомления: ${n} новых` : 'Уведомления'} onClick=${() => setOpen(true)}><${Icon} n="bell" />${n > 0 && html`<span class="count">${n > 99 ? '99+' : n}</span>`}</button>
    ${open && html`<${Inbox} onClose=${() => setOpen(false)} />`}`;
}
function Inbox({ onClose }) {
  const [data] = useLive('/notifications');
  useEffect(() => { if (data?.items.some((x) => !x.is_read)) api('/notifications/read', {}).catch(() => {}); }, [!!data]);
  return html`<${Dialog} title="Уведомления" onClose=${onClose}>${(close) => html`<div class="row between"><h2>Уведомления</h2><button type="button" class="iconbtn" aria-label="Закрыть" onClick=${close}><${Icon} n="x" /></button></div>
    ${data && !data.items.length ? html`<p class="muted">Здесь появятся ответы клиентов и сообщения о тех, кто заинтересовался.</p>` : html`<ul class="feed" style="max-height:60vh;overflow:auto">${data?.items.map((x) => html`<li key=${x.id}><${Icon} n=${KIND[x.kind] || 'info'} /><button type="button" class="grow" style="text-align:left" disabled=${!x.lead_id} onClick=${() => { close(); go(`/chats/${x.lead_id}`); }}><b>${x.title}</b><p class="small muted">${x.body}</p></button><time>${when(x.ts)}</time></li>`)}</ul>`}`}<//>`;
}

function Login() {
  const [pw, setPw] = useState(''), [busy, run] = useAction();
  const submit = (e) => { e.preventDefault(); run('in', async () => { await api('/login', { password: pw }); await boot(); }); };
  return html`<div class="login view"><form onSubmit=${submit}><img src="/static/icon.svg" alt="" /><h1>Знахідка</h1><label><span class="sr">Пароль</span><input class="input" type="password" autocomplete="current-password" placeholder="Пароль" value=${pw} onInput=${(e) => setPw(e.target.value)} autofocus /></label><button class="btn primary" disabled=${busy || !pw}>Войти</button></form></div>`;
}

function Shell() {
  const { path, pulse, offline } = useStore();
  const [panel, setPanel] = useState(false);
  const g = useEngine();
  const root = '/' + (path.split('/')[1] || '');
  const [, , title, View] = NAV.find((n) => n[0] === root) || NAV[0];
  const id = Number(path.split('/')[2]) || null;
  useEffect(() => { document.title = `${title} · Знахідка`; }, [title]);
  const badge = (p) => (p === '/queue' ? pulse?.counts.queue : p === '/chats' ? pulse?.counts.human : 0);
  const link = ([p, icon, l], short) => html`<a key=${p} href=${p} aria-current=${p === root ? 'page' : undefined}><${Icon} n=${icon} />${short && p === '/connections' ? 'Каналы' : l}${badge(p) > 0 && html`<span class="count">${badge(p)}</span>`}</a>`;
  return html`<div class="shell">
    <aside class="side"><div class="brand"><img src="/static/icon.svg" alt="" />Знахідка</div><nav class="nav" aria-label="Разделы">${NAV.map((n) => link(n))}</nav>
      <div class="engine"><${EngineLines} /></div><div class="sidefoot"><${ThemeBtn} /><${Bell} />${pulse?.connections.password && html`<button type="button" class="iconbtn" aria-label="Заблокировать" title="Заблокировать" onClick=${async () => { await api('/logout', {}); set({ locked: true }); }}><${Icon} n="lock" /></button>`}</div></aside>
    <div class="topbar"><div class="brand"><img src="/static/icon.svg" alt="" /></div><button type="button" class="pill" onClick=${() => setPanel(true)}><span class=${'dot ' + (g.search.dot === 'err' || g.ai.dot === 'err' ? 'err' : g.search.on || g.ai.on ? 'on' : '')} />${g.search.on || g.ai.on ? 'Работает' : 'Остановлено'}</button><${ThemeBtn} /><${Bell} /></div>
    <main class="main">${offline && html`<div style="margin-bottom:16px"><${Note2} /></div>`}<div class="view" key=${root}><${View} id=${id} /></div></main>
    <nav class="tabbar" aria-label="Разделы">${NAV.map((n) => link(n, true))}</nav>
    ${panel && html`<${Dialog} title="Управление" onClose=${() => setPanel(false)}>${(close) => html`<div class="row between"><h2>Управление</h2><button type="button" class="iconbtn" aria-label="Закрыть" onClick=${close}><${Icon} n="x" /></button></div><div class="engine" style="margin:0"><${EngineLines} /></div>`}<//>`}
  </div>`;
}
const Note2 = () => html`<div class="note bad" role="alert"><${Icon} n="warn" /><div>Приложение не отвечает. Запустите его снова двойным кликом по файлу start.command.</div></div>`;

function App() {
  const s = useStore();
  return html`${s.locked ? html`<${Login} />` : s.boot ? html`<${Shell} />` : null}<div class="toasts" role="status" aria-live="polite">${s.toasts.map((t) => html`<div key=${t.id} class=${'toast' + (t.bad ? ' bad' : '')}>${t.text}</div>`)}</div>`;
}

boot().catch(() => set({ offline: true })).finally(() => {
  const root = document.getElementById('app'); root.textContent = '';
  if (!state.boot && !state.locked) { root.innerHTML = '<div class="login"><p>Приложение не отвечает. Запустите start.command и обновите страницу.</p></div>'; return; }
  render(html`<${App} />`, root);
});
