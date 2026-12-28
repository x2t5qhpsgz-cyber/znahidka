// Карточка клиента и переписка с ним.
import { html, useEffect, useLayoutEffect, useRef, useState } from '/static/vendor/preact-htm.js';
import { api, copy, host, label, leadName, money, phone, safeUrl, state, toast, useAction, useLive, useStore, when } from '../lib.js';
import { Btn, CH_ICON, Confirm, cur, Dialog, Field, Icon, Loading, Note, Quality, Seg, Select, SiteBadge, StatusBadge, Switch } from '../ui.js';

const google = (l) => 'https://www.google.com/search?q=' + encodeURIComponent(`${leadName(l)} ${state.boot.cities.find((c) => c.key === l.city)?.uk || ''} сайт`);

export function LeadSheet({ id, onClose }) {
  const [d, reload, error, setD] = useLive(`/leads/${id}`);
  const [tab, setTab] = useState('info');
  return html`<${Dialog} kind="sheet" title="Карточка клиента" onClose=${onClose}>${(close) => !d ? html`<div class="top"><div class="row between"><h2>${error || 'Загрузка'}</h2><button type="button" class="iconbtn" aria-label="Закрыть" onClick=${close}><${Icon} n="x" /></button></div></div>${!error && html`<${Loading} />`}` : html`
    <div class="top"><div class="row between" style="align-items:flex-start"><div class="grow"><h2 style="font-size:22px">${leadName(d.lead)}</h2><p class="small muted">${label('cities', d.lead.city)}, ${label('categories', d.lead.category).toLowerCase()}. Источник: ${d.lead.source === 'google' ? html`<span translate="no">Google Maps</span>` : label('sources', d.lead.source)}</p></div><button type="button" class="iconbtn" aria-label="Закрыть" onClick=${close}><${Icon} n="x" /></button></div>
      <${Seg} title="Раздел" value=${tab} onChange=${setTab} items=${[['info', 'Карточка'], ['chat', `Переписка${d.messages.length ? ` (${d.messages.filter((m) => m.status !== 'rejected').length})` : ''}`]]} /></div>
    ${tab === 'info' ? html`<div class="scroll"><${Info} d=${d} setD=${setD} reload=${reload} close=${close} /></div>` : html`<div class="grow" style="min-height:0"><${Thread} d=${d} setD=${setD} /></div>`}`}<//>`;
}

function Info({ d, setD, reload, close }) {
  const l = d.lead, ai = useStore().pulse?.connections.claude.connected;
  const [busy, run] = useAction();
  const [edit, setEdit] = useState(null), [del, setDel] = useState(false), [forget, setForget] = useState(false), [notes, setNotes] = useState(l.notes);
  const patch = (body, done) => run('patch', async () => setD(await api(`/leads/${l.id}`, body, 'PATCH')), done);
  const rows = [['phone', 'phone', 'Телефон', phone(l.phone), l.phone && `tel:${l.phone}`], ['email', 'mail', 'Почта', l.email, l.email && `mailto:${l.email}`], ['instagram', 'insta', 'Instagram', l.instagram && '@' + l.instagram, `https://instagram.com/${l.instagram}`], ['facebook', 'face', 'Facebook', l.facebook, `https://facebook.com/${l.facebook}`], ['telegram', 'plane', 'Telegram', l.telegram && '@' + l.telegram, `https://t.me/${l.telegram}`]];
  return html`
    ${l.needs_human && html`<div style="margin-bottom:18px"><${Note} kind="warn" icon="warn"><b>Нужно ваше участие.</b> ${l.needs_human} <button type="button" class="btn plain" style="min-height:0;padding:0 4px" onClick=${() => patch({ needs_human: null })}>Готово</button><//></div>`}
    ${l.outreach_error && html`<div style="margin-bottom:18px"><${Note} icon="info">${l.outreach_error}<//></div>`}
    ${l.suppressed && html`<div style="margin-bottom:18px"><${Note} kind="bad" icon="x">Компания попросила не писать ей. Отправка заблокирована. <button type="button" class="btn plain" style="min-height:0;padding:0 4px" onClick=${() => run('uns', async () => setD(await api(`/leads/${l.id}/unsuppress`, {})))}>Клиент сам вернулся к разговору</button><//></div>`}
    <section class="section"><div class="two">
      <${Field} label="Статус"><${Select} value=${l.status} options=${state.boot.statuses} onChange=${(status) => patch({ status }, 'Статус изменён')} /><//>
      ${l.status === 'won' ? html`<${Money} key="deal" label=${`Сумма сделки, ${cur()}`} value=${l.deal_value ?? l.estimated_value} save=${(deal_value) => patch({ deal_value })} />` : html`<${Money} key="est" label=${`Возможная сумма, ${cur()}`} value=${l.estimated_value} save=${(estimated_value) => patch({ estimated_value })} />`}</div>
      <${Range} value=${l.interest} save=${(interest) => patch({ interest })} />
      <div class="rowline"><div><h3>AI ведёт этот диалог</h3><p class="hint">Выключите, чтобы отвечать самостоятельно</p></div><${Switch} on=${!l.ai_paused} title="AI ведёт диалог" onChange=${(on) => patch({ ai_paused: !on })} /></div></section>

    <section class="section"><div class="row between"><h2>Сайт</h2><${SiteBadge} s=${l.site_status} verified=${l.verified} /></div>
      ${l.website && html`<div class="row"><a href=${safeUrl(l.website)} target="_blank" rel="noopener noreferrer" class="cut">${host(l.website)}</a>${l.site_score !== null && html`<span class="small muted">оценка ${l.site_score} из 100</span>`}</div>`}
      ${l.site_findings.length > 0 && html`<ul class="bullets">${l.site_findings.map((x) => html`<li key=${x.code}>${x.ru}</li>`)}</ul>`}
      ${!l.verified && html`<${Note} kind="warn" icon="warn">В источнике сайт не указан, но это ещё не значит, что его нет. ${ai ? 'AI проверит это перед первым сообщением.' : 'Проверьте перед первым сообщением.'}<//>`}
      <div class="row wrap"><a class="btn" href=${google(l)} target="_blank" rel="noopener noreferrer"><${Icon} n="search" />Найти в Google</a>
        ${(ai || l.website) && html`<${Btn} icon="spark" busy=${busy === 'ai'} onClick=${() => run('ai', async () => setD(await api(`/leads/${l.id}/research`, {})), 'Проверка завершена')}>${ai ? 'Проверить с AI' : 'Проверить сайт ещё раз'}<//>`}
        ${!l.verified && html`<${Btn} icon="check" onClick=${() => patch({ site: 'none' }, 'Отмечено: сайта нет')}>Сайта нет<//>`}
        <${Btn} icon="edit" onClick=${() => setEdit(['website', l.website || ''])}>Указать сайт<//></div>
      ${edit?.[0] === 'website' && html`<${EditRow} edit=${edit} setEdit=${setEdit} busy=${busy} save=${() => patch({ website: edit[1] }).then(() => setEdit(null))} placeholder="salon.ua" />`}</section>

    <section class="section"><h2>Контакты</h2><div class="kv">${rows.map(([k, icon, name, text, href]) => html`<div key=${k}><${Icon} n=${icon} />${edit?.[0] === k ? html`<div class="grow"><${EditRow} edit=${edit} setEdit=${setEdit} busy=${busy} save=${() => patch({ [k]: edit[1] }, 'Сохранено').then(() => setEdit(null))} placeholder=${name} /></div>` : html`<span class="grow cut">${text ? html`<a href=${href} target=${href.startsWith('http') ? '_blank' : undefined} rel="noopener noreferrer">${text}</a>` : html`<span class="muted">${name}: не найден</span>`}</span><button type="button" class="iconbtn" aria-label=${`Изменить: ${name}`} onClick=${() => setEdit([k, l[k] || ''])}><${Icon} n="edit" /></button>`}</div>`)}
      ${l.address && html`<div><${Icon} n="pin" /><span class="grow">${l.address}</span></div>`}
      ${l.olx && html`<div><${Icon} n="out" /><a class="grow cut" href=${safeUrl(l.olx)} target="_blank" rel="noopener noreferrer">Объявление на OLX</a></div>`}</div></section>

    ${(l.analysis.about || l.analysis.needs || l.analysis.summary) && html`<section class="section"><h2>Что известно AI</h2>${l.analysis.summary && html`<p><b>Переписка.</b> ${l.analysis.summary}</p>`}${l.analysis.about && html`<p>${l.analysis.about}</p>`}${l.analysis.needs?.length > 0 && html`<div><p class="label" style="margin-bottom:5px">Чем поможет сайт</p><ul class="bullets">${l.analysis.needs.map((x) => html`<li key=${x}>${x}</li>`)}</ul></div>`}${l.analysis.service && html`<p class="small muted">Подходит: <span lang="uk">${l.analysis.service}</span></p>`}</section>`}

    <section class="section"><${Field} label="Заметки, видны только вам"><textarea rows="3" value=${notes} onInput=${(e) => setNotes(e.target.value)} onBlur=${() => notes !== l.notes && patch({ notes }, 'Заметка сохранена')} /><//></section>
    <section class="section"><div class="row between"><span class="small muted">Найден ${when(l.created_at)}</span><${Btn} kind="danger" icon="trash" onClick=${() => setDel(true)}>Удалить клиента<//></div></section>
    ${del && html`<${Confirm} title="Удалить клиента?" text="Карточка и вся переписка с ним исчезнут без возможности восстановления." action="Удалить" onClose=${() => setDel(false)} onYes=${() => run('del', async () => { await api(`/leads/${l.id}?forget=${forget}`, undefined, 'DELETE'); setTimeout(close, 260); }, 'Клиент удалён')}>
      <label class="row"><input type="checkbox" checked=${!forget} onChange=${(e) => setForget(!e.target.checked)} /><span>Больше не находить эту компанию</span></label><//>`}`;
}

const EditRow = ({ edit, setEdit, save, busy, placeholder }) => html`<form class="row" onSubmit=${(e) => { e.preventDefault(); save(); }}><input class="input grow" value=${edit[1]} placeholder=${placeholder} aria-label=${placeholder} onInput=${(e) => setEdit([edit[0], e.target.value])} autofocus /><button class="btn primary" disabled=${!!busy}>Сохранить</button><button type="button" class="iconbtn" aria-label="Отменить" onClick=${() => setEdit(null)}><${Icon} n="x" /></button></form>`;

function Money({ label: l, value, save }) {
  const [v, setV] = useState(value ?? '');
  useEffect(() => setV(value ?? ''), [value]);
  return html`<${Field} label=${l}><input type="number" min="0" step="500" inputmode="numeric" value=${v} onInput=${(e) => setV(e.target.value)} onBlur=${() => v !== '' && Number(v) !== value && save(Math.max(0, Math.round(Number(v))))} /><//>`;
}
function Range({ value, save }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return html`<label class="field"><span class="row between">Уровень заинтересованности<b class="num" style="color:var(--ink)">${v} из 100</b></span><input type="range" min="0" max="100" step="5" value=${v} onInput=${(e) => setV(+e.target.value)} onChange=${(e) => save(+e.target.value)} /></label>`;
}

// --- переписка ---------------------------------------------------------------------------
const STATE = { pending: 'Ждёт одобрения', approved: 'Одобрено, скоро отправится', ready: 'Готово, отправьте сами', failed: 'Не отправлено', rejected: 'Не отправлялось', sending: 'Отправляется' };

export function Thread({ d, setD }) {
  const { lead: l, messages } = d;
  const [mode, setMode] = useState(null), [busy, run] = useAction();
  const { pulse } = useStore();
  const box = useRef();
  useLayoutEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [messages.length, l.id]);
  const draft = messages.some((m) => ['pending', 'approved', 'ready', 'failed'].includes(m.status));
  const sent = messages.some((m) => m.status === 'sent');
  return html`<div class="thread"><div class="bubbles" ref=${box}>
      ${!messages.length && html`<p class="muted" style="margin:auto;text-align:center;max-width:34ch">Переписки пока нет. AI может подготовить первое сообщение, вы увидите его до отправки.</p>`}
      ${messages.map((m) => html`<${Bubble} key=${m.id} m=${m} />`)}</div>
    <div class="composer">${mode ? html`<${Compose} mode=${mode} lead=${l} messages=${messages} close=${() => setMode(null)} setD=${setD} />` : html`<div class="row wrap">
      ${draft ? html`<a class="btn primary" href="/queue">Проверить черновик</a>` : !l.suppressed && html`<${Btn} kind="primary" icon="spark" busy=${busy} onClick=${() => run('d', async () => setD(await api(`/leads/${l.id}/draft`, {})), 'Черновик готов, проверьте его в «Одобрении»')}>${l.last_in_at > (l.last_out_at || 0) ? 'Подготовить ответ' : sent ? 'Подготовить напоминание' : 'Подготовить первое сообщение'}<//>`}
      ${!l.suppressed && html`<${Btn} icon="edit" onClick=${() => setMode('out')}>Написать самому<//>`}
      ${sent && html`<${Btn} icon="chat" onClick=${() => setMode('in')}>Вставить ответ клиента<//>`}</div>`}</div></div>`;
}

function Bubble({ m }) {
  const out = m.direction === 'out', draft = out && !['sent', 'sending'].includes(m.status);
  return html`<div class=${`bubble ${out ? 'out' : 'in'}${draft ? ' draft' : ''}${m.status === 'rejected' ? ' rejected' : ''}`} lang="uk">${m.body}</div>
    <div class=${'meta ' + (out ? 'out' : '')}>${label('channels', m.channel)}, ${when(m.sent_at || m.created_at)}${out && ({ ai: ', AI', template: ', шаблон', user: ', вы' }[m.author] || '')}${draft && html`. ${STATE[m.status]}${m.error ? `: ${m.error.toLowerCase()}` : ''}`}</div>`;
}

function Compose({ mode, lead, messages, close, setD }) {
  const channels = state.boot.channels.filter((c) => (mode === 'in' ? true : lead.links[c.key]));
  const [text, setText] = useState(''), [ch, setCh] = useState((channels.find((c) => c.key === (lead.channel || Object.keys(lead.links)[0])) || channels[0])?.key), [report, setReport] = useState(null);
  const [busy, run] = useAction();
  if (!channels.length) return html`<${Note} icon="info">Для этой компании нет ни одного контакта. Добавьте его в карточке.<//><${Btn} onClick=${close}>Закрыть<//>`;
  const send = () => run('go', async () => {
    if (mode === 'in') { setD(await api(`/leads/${lead.id}/inbound`, { body: text, channel: ch })); toast('Ответ добавлен'); return close(); }
    const r = await api(`/leads/${lead.id}/messages`, { body: text, channel: ch });
    setD(await api(`/leads/${lead.id}`));
    toast(r.report.ok ? 'Проверено. Отправьте из «Одобрения»' : 'Есть ошибки, исправьте их в «Одобрении»', !r.report.ok); close();
  });
  return html`<textarea class="input" rows="4" autofocus lang="uk" value=${text} aria-label=${mode === 'in' ? 'Ответ клиента' : 'Ваше сообщение'} placeholder=${mode === 'in' ? 'Вставьте сюда, что ответил клиент' : 'Ваше сообщение українською'} onInput=${(e) => setText(e.target.value)} />
    <div class="row wrap"><div style="width:170px"><${Select} title="Канал" value=${ch} onChange=${setCh} options=${channels} /></div><span class="grow" /><${Btn} onClick=${close}>Отмена<//><${Btn} kind="primary" busy=${busy} disabled=${!text.trim()} onClick=${send}>${mode === 'in' ? 'Добавить' : 'Проверить'}<//></div>`;
}
