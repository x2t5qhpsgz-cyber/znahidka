import { html, useEffect, useRef, useState } from '/static/vendor/preact-htm.js';
import { api, set, state, toast, useAction } from '../lib.js';
import { Btn, Confirm, cur, Field, Icon, Note, Quality, Seg, Select, Switch } from '../ui.js';

const TABS = [['who', 'Профиль'], ['price', 'Услуги и цены'], ['find', 'Поиск'], ['talk', 'Общение'], ['control', 'Расписание и контроль'], ['safe', 'Данные и безопасность']];
const DAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];

export function SettingsView() {
  const [s, setS] = useState(state.boot.settings), [tab, setTab] = useState('who'), [status, setStatus] = useState(null), [err, setErr] = useState({});
  const pending = useRef({}), timer = useRef(), latest = useRef(s);
  // Сохраняем сами через полсекунды после последнего изменения.
  const flush = async () => {
    clearTimeout(timer.current);
    const patch = pending.current; pending.current = {};
    if (!Object.keys(patch).length) return;
    setStatus('saving');
    try {
      const saved = await api('/settings', patch, 'PUT');
      set({ boot: { ...state.boot, settings: saved } }); setErr({}); setStatus('saved');
    } catch (e) { pending.current = { ...patch, ...pending.current }; setErr({ text: e.message, field: (e.field || Object.keys(patch)[0]).split('.')[0] }); setStatus('error'); }
  };
  const up = (patch) => { latest.current = { ...latest.current, ...patch }; setS(latest.current); pending.current = { ...pending.current, ...patch }; clearTimeout(timer.current); timer.current = setTimeout(flush, 550); };
  useEffect(() => () => { flush(); }, []);
  const p = { s, up, err };
  return html`<header class="head"><div><h1>Настройки</h1><p>Изменения сохраняются сами</p></div><div style="min-height:24px" role="status">${status === 'saved' && html`<span class="saved"><${Icon} n="check" />Сохранено</span>`}${status === 'error' && html`<span class="err">Не сохранено: ${err.text}</span>`}</div></header>
    <div class="segbar"><${Seg} title="Раздел настроек" value=${tab} onChange=${setTab} items=${TABS} /></div>
    <div class="form view" key=${tab}>${tab === 'who' ? html`<${Who} ...${p} />` : tab === 'price' ? html`<${Price} ...${p} />` : tab === 'find' ? html`<${Find} ...${p} />` : tab === 'talk' ? html`<${Talk} ...${p} flush=${flush} />` : tab === 'control' ? html`<${Control} ...${p} />` : html`<${Safe} />`}</div>`;
}

const text = ({ s, up, err }, k, l, hint, rest = {}) => html`<${Field} label=${l} hint=${hint} error=${err.field === k && err.text}><input value=${s[k]} onInput=${(e) => up({ [k]: e.target.value })} ...${rest} /><//>`;
const area = ({ s, up, err }, k, l, hint, rows, rest = {}) => html`<${Field} label=${l} hint=${hint} error=${err.field === k && err.text}><textarea rows=${rows} value=${s[k]} onInput=${(e) => up({ [k]: e.target.value })} ...${rest} /><//>`;
// Пустое поле во время набора не отправляем как ноль.
const Num = ({ s, up, k, min, max, step = 1, title }) => {
  const [v, setV] = useState(s[k]);
  const bad = v === '' || +v < min || +v > max;
  return html`<input class="input short num" type="number" inputmode="numeric" aria-label=${title} aria-invalid=${String(bad)} min=${min} max=${max} step=${step} value=${v} onInput=${(e) => { const x = e.target.value; setV(x); if (x !== '' && +x >= min && +x <= max) up({ [k]: step < 1 ? +x : Math.round(+x) }); }} onBlur=${() => bad && setV(s[k])} />`;
};
const Row = ({ t, hint, children, tall }) => html`<div class=${'rowline' + (tall ? ' tall' : '')}><div><h3>${t}</h3>${hint && html`<p class="hint">${hint}</p>`}</div>${children}</div>`;
const Chips = ({ items, value, onChange, title }) => html`<div class="chips" role="group" aria-label=${title}>${items.map((i) => { const on = value.includes(i.key); return html`<button type="button" key=${i.key} class="chip" aria-pressed=${String(on)} onClick=${() => onChange(on ? value.filter((x) => x !== i.key) : [...value, i.key])}>${i.label}</button>`; })}</div>`;

const Who = (p) => html`<section class="card stack"><div class="two">${text(p, 'sender_name', 'Имя, от которого ведётся переписка', 'Так AI представляется клиентам', { placeholder: 'Олена', lang: 'uk' })}${text(p, 'manager_name', 'Имя AI-менеджера', 'Видите только вы')}</div>
    <div class="rowline"><div><h3>Род в сообщениях</h3><p class="hint">Например, «хотіла» или «хотів»</p></div><${Seg} title="Род" value=${p.s.sender_gender} onChange=${(v) => p.up({ sender_gender: v })} items=${[['f', 'Женский'], ['m', 'Мужской']]} /></div></section>
  <section class="card stack">${text(p, 'company_name', 'Название вашей компании', 'Если работаете один, укажите имя или псевдоним', { placeholder: 'Веб Майстерня', lang: 'uk' })}${text(p, 'company_contacts', 'Контакты для подписи', 'Телефон или сайт. Закон требует, чтобы отправителя можно было узнать', { placeholder: '+380 67 123 45 67' })}
    ${area(p, 'services_description', 'Описание услуг', 'Что вы делаете, чем отличаетесь, что входит в работу. AI использует только факты отсюда и ничего не придумывает. Можно писать по-русски, клиентам он напишет по-украински', 6)}</section>`;

function Price(p) {
  const { s, up, err } = p;
  const edit = (i, patch) => up({ services: s.services.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
  const n = (v) => Math.max(0, Math.round(+v || 0));
  return html`<section class="card stack"><div class="row between"><h2>Услуги</h2><${Seg} title="Валюта" value=${s.currency} onChange=${(currency) => up({ currency })} items=${[['UAH', '₴'], ['USD', '$'], ['EUR', '€']]} /></div>
      ${s.services.map((x, i) => html`<div class="service" key=${i}><${Field} label="Название, українською"><input lang="uk" value=${x.name} onInput=${(e) => edit(i, { name: e.target.value })} /><//><${Field} label="Цена от"><input type="number" min="0" step="500" value=${x.price_from} onChange=${(e) => edit(i, { price_from: n(e.target.value), price_to: Math.max(x.price_to, n(e.target.value)) })} /><//><${Field} label="до"><input type="number" min="0" step="500" value=${x.price_to} onChange=${(e) => edit(i, { price_to: Math.max(x.price_from, n(e.target.value)) })} /><//><${Field} label="Срок"><input lang="uk" value=${x.term} onInput=${(e) => edit(i, { term: e.target.value })} /><//><button type="button" class="iconbtn" aria-label=${`Удалить услугу ${x.name}`} onClick=${() => up({ services: s.services.filter((_, j) => j !== i) })}><${Icon} n="trash" /></button></div>`)}
      ${err.field === 'services' && html`<p class="err">${err.text}</p>`}<div><${Btn} icon="plus" onClick=${() => up({ services: [...s.services, { name: 'Нова послуга', price_from: s.min_price, price_to: s.max_price, term: '' }] })}>Добавить услугу<//></div></section>
    <section class="card"><${Row} t=${`Минимальная стоимость проекта, ${cur()}`} hint="Сообщение с ценой ниже не пройдёт проверку"><${Num} ...${p} k="min_price" min=${0} max=${1e8} step=${500} title="Минимальная стоимость" /><//><${Row} t=${`Максимальная стоимость проекта, ${cur()}`} hint="Сообщение с ценой выше не пройдёт проверку"><${Num} ...${p} k="max_price" min=${0} max=${1e8} step=${500} title="Максимальная стоимость" /><//>${['min_price', 'max_price'].includes(err.field) && html`<p class="err">${err.text}</p>`}</section>`;
}

function Find(p) {
  const { s, up } = p, b = state.boot, c = state.pulse.connections;
  const need = { google: !c.google.connected && 'нужен ключ Google', web: !c.claude.connected && 'нужен Claude' };
  ['olx', 'instagram', 'facebook', 'catalogs'].forEach((k) => { need[k] = need.web; });
  return html`<section class="card stack"><h2>Категории бизнеса</h2><${Chips} title="Категории" items=${b.categories} value=${s.categories} onChange=${(categories) => up({ categories })} /></section>
    <section class="card stack"><h2>Города</h2><${Chips} title="Города" items=${b.cities} value=${s.cities} onChange=${(cities) => up({ cities })} /></section>
    <section class="card"><${Row} t="Новых клиентов в день" hint="Когда план выполнен, поиск ждёт следующего дня"><${Num} ...${p} k="leads_per_day" min=${1} max=${300} title="Клиентов в день" /><//><${Row} t="Только с контактами" hint="Пропускать компании без телефона, почты и соцсетей"><${Switch} on=${s.require_contact} title="Только с контактами" onChange=${(require_contact) => up({ require_contact })} /><//></section>
    <section class="card"><h2 style="margin-bottom:12px">Где искать</h2>${b.sources.filter((x) => x.key !== 'manual').map((x) => html`<${Row} key=${x.key} t=${x.label} hint=${need[x.key] ? `Пока не работает: ${need[x.key]}` : { open: 'Страницы Facebook, Microsoft, Foursquare. Обновляется раз в месяц', google: 'Официальный Places API', web: 'Поиск по всему интернету через Claude' }[x.key] || 'Публичные страницы через веб-поиск Claude'}><${Switch} on=${s.sources.includes(x.key)} title=${x.label} onChange=${(on) => up({ sources: on ? [...s.sources, x.key] : s.sources.filter((k) => k !== x.key) })} /><//>`)}</section>`;
}

function Talk(p) {
  const { s, up, flush } = p, b = state.boot;
  const [preview, setPreview] = useState(null), [busy, run] = useAction();
  const show = (kind) => run(kind, async () => { await flush(); setPreview({ kind, ...(await api('/settings/preview', { kind })) }); });
  const template = (k, kind, l) => html`<section class="card stack"><div class="row between"><h2>${l}</h2>${s[k] !== b.defaults[k] && html`<button type="button" class="btn plain" onClick=${() => up({ [k]: b.defaults[k] })}>Вернуть исходный</button>`}</div>${area(p, k, 'Текст українською', '', kind === 'first' ? 11 : 7, { lang: 'uk' })}
    <p class="hint">Подстановки: ${b.placeholders.map((x) => html`<code key=${x} style="margin-right:5px">{${x}}</code>`)}</p><div><${Btn} icon="check" busy=${busy === kind} onClick=${() => show(kind)}>Показать пример и проверить<//></div>
    ${preview?.kind === kind && html`<div class="stack" style="padding-top:14px;border-top:1px solid var(--line)"><p class="label">Так получит «${preview.lead}»</p><p class="letter" lang="uk">${preview.report.text}</p><${Quality} q=${preview.report} /></div>`}</section>`;
  return html`<section class="card stack"><h2>Стиль общения</h2><${Seg} title="Стиль" value=${s.tone} onChange=${(tone) => up({ tone })} items=${[['friendly', 'Дружелюбный'], ['business', 'Деловой'], ['brief', 'Краткий'], ['custom', 'Свой']]} />
      ${s.tone === 'custom' ? area(p, 'tone_custom', 'Опишите стиль', 'Например: «спокойно, с лёгким юмором, без канцелярита»', 3) : html`<p class="hint">Во время разговора AI подстраивается под стиль клиента. Пишет всегда на украинском.</p>`}
      <${Row} t="AI дорабатывает шаблоны" hint="Меняет текст под каждую компанию. Выключите, чтобы отправлялся ровно ваш текст"><${Switch} on=${s.personalize} title="AI дорабатывает шаблоны" onChange=${(personalize) => up({ personalize })} /><//></section>
    ${template('first_template', 'first', 'Первое сообщение')}
    ${template('followup_template', 'followup', 'Повторное сообщение')}
    <section class="card"><${Row} t="Тема письма" tall><input class="input" style="width:340px" lang="uk" value=${s.email_subject} aria-label="Тема письма" onInput=${(e) => up({ email_subject: e.target.value })} /><//><${Row} t="Напомнить через, дней"><${Num} ...${p} k="followup_days" min=${1} max=${30} title="Дней до напоминания" /><//><${Row} t="Сколько раз напоминать" hint="Не больше двух: дальше это уже навязчивость"><${Seg} title="Напоминаний" value=${s.max_followups} onChange=${(max_followups) => up({ max_followups })} items=${[[0, 'Нет'], [1, '1'], [2, '2']]} /><//></section>
    <section class="card stack"><h2>Каналы связи</h2><${Chips} title="Каналы" items=${b.channels} value=${s.channels} onChange=${(channels) => up({ channels })} /><p class="hint">Почта отправляется автоматически. В Instagram, Facebook, Viber, WhatsApp и OLX правила не разрешают программам писать первыми, поэтому там текст отправляете вы: одно нажатие копирует его и открывает чат.</p></section>
    <${Dictionary} ...${p} />`;
}

function Dictionary({ s, up }) {
  const [w, setW] = useState('');
  const add = (e) => { e.preventDefault(); const x = w.trim(); if (x && !s.dictionary.includes(x)) up({ dictionary: [...s.dictionary, x] }); setW(''); };
  return html`<section class="card stack"><h2>Мой словарь</h2><p class="hint">Слова, которые проверка не должна считать ошибкой: названия, термины.</p><form class="row" onSubmit=${add}><input class="input" lang="uk" value=${w} aria-label="Новое слово" onInput=${(e) => setW(e.target.value)} /><button class="btn" disabled=${!w.trim()}>Добавить</button></form>${s.dictionary.length > 0 && html`<div class="chips">${s.dictionary.map((x) => html`<button type="button" key=${x} class="chip" title="Убрать" onClick=${() => up({ dictionary: s.dictionary.filter((y) => y !== x) })}>${x} ×</button>`)}</div>`}</section>`;
}

function Control(p) {
  const { s, up, err } = p;
  const mode = (k, t, d) => html`<label><input type="radio" name="approval" checked=${s.approval === k} onChange=${() => up({ approval: k })} /><div><h3>${t}</h3><p class="hint">${d}</p></div></label>`;
  return html`<section class="card stack"><h2>Кто решает, что отправить</h2><div class="radio" role="radiogroup">${mode('all', 'Я одобряю каждое сообщение', 'Ничего не уходит без вашего нажатия. Лучший вариант для начала')}${mode('first', 'Я одобряю первое, дальше AI отвечает сам', 'Если клиент просит договор, скидку или встречу, AI всё равно позовёт вас')}${mode('auto', 'AI пишет и отвечает самостоятельно', 'Только там, где это официально разрешено: почта и активные чаты Telegram. Нужен подключённый Claude')}</div></section>
    <section class="card"><h2 style="margin-bottom:12px">Рабочее время AI-менеджера</h2><${Row} t="Дни" tall><${Chips} title="Рабочие дни" items=${DAYS.map((label, key) => ({ key, label }))} value=${s.work_days} onChange=${(work_days) => up({ work_days })} /><//><${Row} t="Часы, по Киеву" hint="Черновики готовятся в любое время, отправка идёт только в эти часы"><div class="row"><input class="input" type="time" aria-label="Начало" value=${s.work_from} onChange=${(e) => e.target.value && up({ work_from: e.target.value })} /><span>до</span><input class="input" type="time" aria-label="Конец" value=${s.work_to} onChange=${(e) => e.target.value && up({ work_to: e.target.value })} /></div><//>${err.field?.startsWith('work') && html`<p class="err">${err.text}</p>`}</section>
    <section class="card"><h2 style="margin-bottom:12px">Ограничения</h2><${Row} t="Первых сообщений в день" hint="Не больше 40. Чем меньше писем в день, тем реже почта попадает в спам"><${Num} ...${p} k="first_per_day" min=${1} max=${40} title="Первых сообщений в день" /><//><${Row} t="Пауза между ними, минут"><${Num} ...${p} k="min_gap_minutes" min=${3} max=${240} title="Пауза" /><//></section>
    <section class="card"><h2 style="margin-bottom:12px">Claude</h2><${Row} t="Модель" hint="Opus пишет лучше всех, Haiku дешевле всего" tall><div class="mid"><${Select} title="Модель" value=${s.ai_model} onChange=${(ai_model) => up({ ai_model })} options=${[{ key: 'claude-opus-5-6', label: 'Claude Opus 5.6' }, { key: 'claude-sonnet-5-6', label: 'Claude Sonnet 5.6' }, { key: 'claude-haiku-5-5', label: 'Claude Haiku 5.5' }]} /></div><//><${Row} t="Лимит расходов в день, $" hint="Когда он исчерпан, AI ждёт следующего дня. Подсчёт приблизительный"><${Num} ...${p} k="ai_budget_usd" min=${0.1} max=${200} step=${0.5} title="Лимит расходов" /><//></section>`;
}

function Safe() {
  const [pw, setPw] = useState({ current: '', new: '' }), [busy, run] = useAction(), [wipe, setWipe] = useState(false), [word, setWord] = useState('');
  const has = state.pulse?.connections.password;
  const save = (body, msg) => run('pw', async () => { await api('/password', body); setPw({ current: '', new: '' }); }, msg);
  return html`<section class="card stack"><h2>Где хранятся данные</h2>${state.boot.cloud ? html`<p>Приложение запущено в GitHub Codespaces. Клиенты, переписка и ключи лежат в вашем Codespace, в папке <code>data</code>, и не попадают в репозиторий. Ключи и пароли зашифрованы. Открыть приложение может только тот, кто вошёл в ваш GitHub, пока вы не сделаете порт публичным.</p><p class="small"><b>GitHub удаляет Codespace, если им долго не пользоваться, вместе с данными.</b> Регулярно скачивайте таблицу клиентов ниже.</p>` : html`<p>Клиенты, переписка и ключи лежат только на этом компьютере, в папке <code>data</code>. Ключи и пароли зашифрованы. Приложение доступно только с этого компьютера.</p>`}<p class="muted small">Наружу уходит лишь то, что нужно для работы: письма вашим клиентам, тексты и сведения о компании для Claude, запросы к источникам поиска.</p></section>
    <section class="card stack"><h2>Пароль на вход</h2><p class="hint">${has ? 'Пароль включён.' : 'Сейчас приложение открывается без пароля.'} ${!state.boot.cloud && html`С паролем его можно открыть и с телефона в той же сети Wi-Fi: запустите файл <code>start-phone.command</code>.`}</p><form class="stack" onSubmit=${(e) => { e.preventDefault(); save(pw, 'Пароль сохранён'); }}><div class="two">${has && html`<${Field} label="Текущий пароль"><input type="password" autocomplete="current-password" value=${pw.current} onInput=${(e) => setPw({ ...pw, current: e.target.value })} /><//>`}<${Field} label="Новый пароль, от 8 символов"><input type="password" autocomplete="new-password" value=${pw.new} onInput=${(e) => setPw({ ...pw, new: e.target.value })} /><//></div><div class="row"><button class="btn primary" disabled=${busy || pw.new.length < 8}>${has ? 'Сменить' : 'Включить пароль'}</button>${has && html`<${Btn} busy=${busy} onClick=${() => save({ current: pw.current, new: '' }, 'Пароль отключён')}>Отключить<//>`}</div></form></section>
    <section class="card stack"><h2>Данные клиентов</h2><div class="row wrap"><a class="btn" href="/api/export.csv" download><${Icon} n="out" />Скачать таблицу</a><${Btn} kind="danger" icon="trash" onClick=${() => setWipe(true)}>Удалить всех клиентов<//></div><p class="hint">Настройки, подключения и список тех, кто просил не писать, останутся.</p></section>
    ${wipe && html`<${Confirm} title="Удалить всех клиентов?" text="Исчезнут все компании, переписка и статистика. Восстановить их нельзя." action="Удалить навсегда" onClose=${() => { setWipe(false); setWord(''); }} onYes=${() => (word === 'УДАЛИТЬ' ? run('w', () => api('/wipe', { confirm: word }), 'Все данные удалены') : toast('Введите слово УДАЛИТЬ', true))}><${Field} label="Чтобы подтвердить, введите УДАЛИТЬ"><input value=${word} onInput=${(e) => setWord(e.target.value)} /><//><//>`}`;
}
