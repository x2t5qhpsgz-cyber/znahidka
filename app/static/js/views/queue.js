import { html, useEffect, useRef, useState } from '/static/vendor/preact-htm.js';
import { api, copy, label, leadName, plural, state, toast, useAction, useLive, useStore, when } from '../lib.js';
import { Btn, CH_ICON, Empty, Icon, Loading, Note, Quality, Select, SiteBadge } from '../ui.js';

const KIND = { first: 'Первое сообщение', followup: 'Напоминание', reply: 'Ответ клиенту', manual: 'Ваше сообщение' };

export function Queue() {
  const { pulse } = useStore();
  const [d, reload, error] = useLive('/queue');
  if (error && !d) return html`<p class="err">${error}</p>`;
  if (!d) return html`<${Loading} />`;
  const wait = d.items.filter((m) => m.status !== 'approved'), going = d.items.filter((m) => m.status === 'approved');
  return html`<header class="head"><div><h1>Одобрение</h1><p>${wait.length ? `${wait.length} ${plural(wait.length, 'сообщение ждёт', 'сообщения ждут', 'сообщений ждут')} вашего решения` : 'Ничего не уйдёт клиенту, пока вы не разрешите'}</p></div></header>
    ${!d.items.length ? html`<section class="card"><${Empty} icon="inbox" title="Всё разобрано"><p>${pulse?.engine.ai === 'running' ? 'AI-менеджер готовит следующие сообщения, они появятся здесь.' : 'Запустите AI-менеджера, и он подготовит сообщения для найденных компаний.'}</p>${pulse?.engine.ai !== 'running' && html`<a class="btn primary" href="/">Перейти к запуску</a>`}<//></section>` : html`<div class="grid">${wait.some((m) => m.quality.engine === 'dictionary') && html`<${Note} icon="info">Орфографию и пунктуацию проверяет словарь, а грамматику и логику проверяет Claude. ${pulse?.connections.claude.connected ? 'Эти сообщения написаны до его подключения, прочитайте их перед отправкой.' : html`Пока он <a href="/connections">не подключён</a>, прочитайте тексты перед отправкой.`}<//>`}${wait.map((m) => html`<${Card} key=${m.id} m=${m} reload=${reload} />`)}
      ${going.length > 0 && html`<h2 style="margin-top:14px">Скоро отправятся</h2>${pulse && (pulse.engine.ai !== 'running' ? html`<${Note} kind="warn" icon="pause">AI-менеджер остановлен, поэтому одобренные сообщения ждут.<//>` : !pulse.working && html`<${Note} icon="info">Сейчас нерабочее время. Отправка начнётся ${when(pulse.next_start) || 'в рабочий день'}.<//>`)}${going.map((m) => html`<${Card} key=${m.id} m=${m} reload=${reload} />`)}`}</div>`}`;
}

function Card({ m, reload }) {
  const l = m.lead, ai = state.pulse?.connections.claude.connected;
  const [edit, setEdit] = useState(null), [busy, run] = useAction(), [opened, setOpened] = useState(false);
  const act = (key, fn, done) => run(key, async () => { await fn(); await reload(); }, done);
  const save = () => act('save', async () => { await api(`/messages/${m.id}`, edit, 'PATCH'); setEdit(null); });
  const ok = m.quality.ok, link = l.links[m.channel], channels = state.boot.channels.filter((c) => l.links[c.key]);
  // Для почты и WhatsApp текст уже в ссылке, для остальных копируем.
  const openLink = async () => { const done = await copy(m.body); setOpened(true); toast(done ? 'Текст скопирован, вставьте его в чат' : 'Скопируйте текст сообщения вручную', !done); };
  const verify = m.kind === 'first' && !l.verified;
  return html`<article class="card msgcard"><aside><div><h3><a href=${`/clients/${l.id}`} style="color:inherit">${leadName(l)}</a></h3><p class="small muted">${label('cities', l.city)}, ${label('categories', l.category).toLowerCase()}</p></div><div><${SiteBadge} s=${l.site_status} verified=${l.verified} /></div>
      <div class="small muted">${KIND[m.kind]}<br />${when(m.created_at)}, ${{ ai: 'написал AI', template: 'по шаблону', user: 'написали вы' }[m.author]}</div>
      <label><span class="sr">Канал</span><${Select} title="Канал" value=${m.channel} disabled=${!!busy} options=${channels} onChange=${(channel) => act('ch', () => api(`/messages/${m.id}`, { channel }, 'PATCH'))} /></label></aside>
    <div class="body">
      ${m.status === 'failed' && html`<${Note} kind="bad" icon="warn">${m.error}<//>`}
      ${m.hold_reason && m.status !== 'approved' && html`<${Note} kind="warn" icon="warn">${m.hold_reason}. ${verify && html`<a href=${'https://www.google.com/search?q=' + encodeURIComponent(`${leadName(l)} ${state.boot.cities.find((c) => c.key === l.city)?.uk || ''}`)} target="_blank" rel="noopener noreferrer">Проверить в Google</a>`}<//>`}
      ${edit ? html`${m.channel === 'email' && html`<label class="field"><span>Тема письма</span><input value=${edit.subject} lang="uk" onInput=${(e) => setEdit({ ...edit, subject: e.target.value })} /></label>`}<${Auto} value=${edit.body} onInput=${(body) => setEdit({ ...edit, body })} />
        <div class="row wrap"><${Btn} kind="primary" busy=${busy === 'save'} disabled=${!edit.body.trim()} onClick=${save}>Сохранить и проверить<//><${Btn} onClick=${() => setEdit(null)}>Отмена<//></div>` : html`
        ${m.channel === 'email' && html`<p class="small"><span class="muted">Тема: </span><b lang="uk">${m.subject}</b></p>`}<p class="letter" lang="uk">${m.body}</p>${m.channel === 'email' && html`<p class="hint">В конце письма добавятся ваша подпись и строка о том, как отписаться.</p>`}
        <${Quality} q=${m.quality} brief />
        <div class="row wrap">
          ${m.status === 'ready' ? html`${link && html`<a class=${'btn ' + (opened ? '' : 'primary')} href=${link} target=${link.startsWith('http') ? '_blank' : undefined} rel="noopener noreferrer" onClick=${openLink}><${Icon} n=${CH_ICON[m.channel]} />Скопировать и открыть ${label('channels', m.channel)}</a>`}<${Btn} kind=${opened ? 'primary' : ''} icon="check" busy=${busy === 'sent'} onClick=${() => act('sent', () => api(`/messages/${m.id}/sent`, {}), 'Отмечено как отправленное')}>Я отправил сообщение<//>`
          : m.status === 'approved' ? html`<${Btn} icon="plane" busy=${busy === 'send'} onClick=${() => act('send', () => api(`/messages/${m.id}/send`, {}), 'Отправлено')}>Отправить сейчас<//>`
          : html`<${Btn} kind="primary" icon="check" disabled=${!ok} busy=${busy === 'ok'} onClick=${() => act('ok', () => api(`/messages/${m.id}/approve`, {}), m.auto ? 'Одобрено, уйдёт в рабочее время' : 'Одобрено, теперь отправьте его')}>Одобрить<//>${m.auto && ok && html`<${Btn} icon="plane" busy=${busy === 'send'} onClick=${() => act('send', () => api(`/messages/${m.id}/send`, {}), 'Отправлено')}>Отправить сейчас<//>`}`}
          <${Btn} icon="edit" onClick=${() => setEdit({ body: m.body, subject: m.subject || '' })}>Изменить<//>
          ${ai && !ok && html`<${Btn} icon="spark" busy=${busy === 'fix'} onClick=${() => act('fix', () => api(`/messages/${m.id}/fix`, {}))}>Исправить ошибки<//>`}
          ${ai && m.kind !== 'manual' && m.status !== 'approved' && html`<${Btn} icon="redo" busy=${busy === 're'} onClick=${() => act('re', () => api(`/messages/${m.id}/rewrite`, {}))}>Другой вариант<//>`}
          <${Btn} kind="danger" busy=${busy === 'no'} onClick=${() => act('no', () => api(`/messages/${m.id}/reject`, {}), 'Сообщение отклонено')}>Отклонить<//></div>`}
    </div></article>`;
}

function Auto({ value, onInput }) {
  const ref = useRef();
  const fit = () => { const t = ref.current; t.style.height = 'auto'; t.style.height = t.scrollHeight + 4 + 'px'; };
  useEffect(fit, [value]);
  return html`<label class="field"><span>Текст сообщения</span><textarea ref=${ref} lang="uk" style="resize:none;overflow:hidden" value=${value} autofocus onInput=${(e) => onInput(e.target.value)} /></label>`;
}
