import { html, useState } from '/static/vendor/preact-htm.js';
import { label, money, num, plural, state, useLive, useStore, when } from '../lib.js';
import { Btn, Icon, Loading, Seg } from '../ui.js';
import { Funnel, Legend, Lines, Table } from '../charts.js';
import { useEngine } from '../engine.js';

const PERIOD = { day: ['за сегодня', 'Вчера к этому часу'], week: ['за 7 дней', 'Неделей раньше'], month: ['за 30 дней', 'Месяцем раньше'] };

function Setup({ pulse }) {
  const c = pulse.connections, profile = !pulse.missing.length;
  const steps = [
    [profile, 'Расскажите о себе', 'Имя, название компании, услуги и цены. Без этого AI не сможет представиться.', '/settings', 'Заполнить'],
    [c.claude.connected, 'Подключите Claude', 'Пишет персональные сообщения, отвечает клиентам, проверяет грамматику и ищет в интернете. Без него работают только шаблоны.', '/connections', 'Подключить'],
    [c.email.connected, 'Подключите почту', 'Единственный канал, где AI официально может написать первым без вашего участия.', '/connections', 'Подключить'],
    [pulse.engine.search === 'running' || pulse.counts.found_today > 0, 'Запустите поиск', 'Работает сразу, без ключей: открытая база украинских компаний уже встроена.', null, null],
  ];
  if (steps.every((s) => s[0])) return null;
  const next = steps.findIndex((s) => !s[0]);
  return html`<section class="card"><header><h2>Что осталось настроить</h2><span class="muted small">${steps.filter((s) => s[0]).length} из ${steps.length}</span></header>
    <ul class="steps">${steps.map(([done, t, d, to, act], i) => html`<li key=${t} class=${done ? 'done' : ''}><span class="mark">${done ? html`<${Icon} n="check" />` : i + 1}</span><div class="grow"><h3>${t}</h3>${!done && html`<p class="small muted">${d}</p>`}</div>${!done && to && html`<a class=${'btn' + (i === next ? ' primary' : '')} href=${to}>${act}</a>`}</li>`)}</ul></section>`;
}

const Progress = ({ v, max, text }) => html`<div><div class="row between small" style="margin-bottom:6px"><span class="muted">${text}</span><span class="num">${num(v)} из ${num(max)}</span></div><div class="bar"><i style=${`width:${Math.min(100, (v / max) * 100)}%`} /></div></div>`;

function Controls({ pulse }) {
  const g = useEngine();
  const mode = { all: 'Каждое сообщение ждёт вашего одобрения', first: 'Первые сообщения одобряете вы, дальше AI отвечает сам', auto: 'AI пишет и отвечает самостоятельно' }[pulse.approval];
  return html`<div class="grid controls">
    <section class="card control"><div><header class="row between" style="margin-bottom:6px"><h2 class="row"><span class=${'dot ' + g.search.dot} />Поиск клиентов</h2><${Btn} icon=${g.search.on ? 'pause' : 'play'} kind=${g.search.on ? '' : 'primary'} busy=${g.busy === 'search'} onClick=${g.toggleSearch}>${g.search.on ? 'Пауза' : g.e.search === 'paused' ? 'Продолжить' : 'Запустить'}<//></header><p class="now">${g.search.on ? g.search.text : 'Находит компании без сайта или с устаревшим сайтом'}</p>${pulse.errors.search && html`<p class="err">${pulse.errors.search.message}</p>`}</div><${Progress} v=${pulse.counts.found_today} max=${pulse.limits.leads_per_day} text="Новых клиентов сегодня" /></section>
    <section class="card control"><div><header class="row between" style="margin-bottom:6px"><h2 class="row"><span class=${'dot ' + g.ai.dot} />AI-менеджер ${state.boot.settings.manager_name}</h2><${Btn} icon=${g.ai.on ? 'stop' : 'play'} kind=${g.ai.on ? '' : 'primary'} busy=${g.busy === 'ai'} onClick=${g.toggleAi}>${g.ai.on ? 'Остановить' : 'Запустить'}<//></header><p class="now">${g.ai.on ? g.ai.text : mode}</p></div><${Progress} v=${pulse.counts.first_today} max=${pulse.limits.first_per_day} text="Первых сообщений сегодня" /></section>
  </div>`;
}

const Kpi = ({ l, total, now, before, period }) => html`<div class="card kpi"><span class="l">${l}</span><span class="v">${num(total)}</span><span class="d"><b class="num">+${num(now)}</b> ${PERIOD[period][0]}</span><span class="d">${PERIOD[period][1]}: <span class="num">${num(before)}</span></span></div>`;

const FEED = { found: ['search', (e) => `Найдена компания: ${label('sites', e.site_status).toLowerCase()}`], sent: ['plane', (e) => `Отправлено в ${label('channels', e.data.channel)}`], reply: ['chat', () => 'Клиент ответил'], interested: ['star', () => 'Клиент заинтересован'], won: ['deal', () => 'Сделка заключена'], declined: ['x', () => 'Клиент отказался'] };

export function Dashboard() {
  const { pulse } = useStore();
  const [period, setPeriod] = useState('week'), [table, setTable] = useState(false);
  const [d, , error] = useLive(`/dashboard?period=${period}`);
  if (error && !d) return html`<p class="err">${error}</p>`;
  if (!d || !pulse) return html`<${Loading} />`;
  const kpi = [['Всего найденных компаний', 'found'], ['Без сайта или с устаревшим', 'no_site'], ['Отправленных сообщений', 'sent'], ['Полученных ответов', 'reply'], ['Заинтересованных клиентов', 'interested'], ['Договорённостей', 'won']];
  const last = d.period === 'day' ? new Date(new Date().toLocaleString('en-US', { timeZone: 'Europe/Kyiv' })).getHours() : d.labels.length - 1;
  const any = d.totals.found > 0;
  return html`<header class="head"><div><h1>Обзор</h1><p>${new Date().toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'Europe/Kyiv' })}</p></div><${Seg} title="Период" value=${period} onChange=${setPeriod} items=${[['day', 'День'], ['week', 'Неделя'], ['month', 'Месяц']]} /></header>
  <div class="grid">
    <${Setup} pulse=${pulse} />
    <${Controls} pulse=${pulse} />
    <div class="grid kpis">${kpi.map(([l, k]) => html`<${Kpi} key=${k} l=${l} total=${d.totals[k]} now=${d.current[k]} before=${d.previous[k]} period=${d.period} />`)}</div>
    <div class="grid split">
      <section class="card"><header><h2>Активность</h2><button type="button" class="btn plain" onClick=${() => setTable(!table)}>${table ? 'График' : 'Таблица'}</button></header>
        ${table ? html`<${Table} labels=${d.labels} series=${d.series} last=${last} />` : html`<${Legend} /><div style="height:12px" /><${Lines} labels=${d.labels} series=${d.series} future=${last} />`}</section>
      <section class="card money"><h2>Потенциальная прибыль</h2><p class="big num">${money(d.money.potential, d.currency)}</p><p class="small muted">${d.money.potential_count ? `Средняя стоимость проектов: ${d.money.potential_count} ${plural(d.money.potential_count, 'клиент', 'клиента', 'клиентов')} в переговорах` : 'Появится, когда клиенты начнут отвечать. Считается по вашим ценам.'}</p>
        <dl><div><dt class="muted">Заключённые сделки</dt><dd>${money(d.money.won, d.currency)}</dd></div><div><dt class="muted">Ждут первого сообщения</dt><dd>${num(d.money.ready_pool)}</dd></div><div><dt class="muted">Расходы на AI сегодня</dt><dd>≈ $${pulse.connections.claude.spent.toFixed(2)} из $${pulse.limits.budget}</dd></div></dl></section>
    </div>
    <div class="grid split">
      <section class="card"><header><h2>Путь клиента</h2><span class="small muted">за всё время, % от прошлого шага</span></header><${Funnel} items=${d.funnel} /></section>
      <section class="card"><header><h2>Последние события</h2></header>${any ? html`<ul class="feed">${d.activity.filter((e) => FEED[e.type]).slice(0, 6).map((e) => html`<li key=${e.id}><${Icon} n=${FEED[e.type][0]} /><div class="grow">${e.lead_id ? html`<a href=${`/clients/${e.lead_id}`} class="cut" style="display:block;color:inherit;font-weight:550">${e.name || 'Компания с Google Maps'}</a>` : html`<span class="muted">Удалённый клиент</span>`}<p class="tiny muted">${FEED[e.type][1](e)}</p></div><time>${when(e.ts)}</time></li>`)}</ul>` : html`<p class="muted small">Запустите поиск, и здесь появятся первые компании.</p>`}</section>
    </div>
    <p class="tiny muted">Данные о компаниях: Overture Maps Foundation, Meta, Microsoft, Foursquare.</p>
  </div>`;
}
