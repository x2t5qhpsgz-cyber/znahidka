import { html, useState } from '/static/vendor/preact-htm.js';
import { go, leadName, useLive, useStore, when } from '../lib.js';
import { Empty, Icon, Loading, Seg, StatusBadge } from '../ui.js';
import { Thread } from './lead.js';

export function Chats({ id }) {
  const [filter, setFilter] = useState('all');
  const [list, , error] = useLive(`/conversations?filter=${filter}`);
  const [d, , , setD] = useLive(id ? `/leads/${id}` : null);
  const show = id && d?.lead.id === id ? d : null;
  return html`<header class="head"><div><h1>Диалоги</h1><p>Вся переписка с клиентами</p></div><${Seg} title="Показать" value=${filter} onChange=${setFilter} items=${[['all', 'Все'], ['replied', 'Ответили'], ['human', 'Ждут вас']]} /></header>
    <section class=${'card chats' + (id ? ' open' : '')}>
      <div class="people">${error ? html`<p class="err" style="padding:18px">${error}</p>` : !list ? html`<${Loading} />` : !list.items.length ? html`<p class="muted small" style="padding:20px">${filter === 'all' ? 'Здесь появятся диалоги, когда вы отправите первые сообщения. Новые черновики ждут в разделе «Одобрение».' : 'Таких диалогов сейчас нет.'}</p>` : list.items.map((l) => html`<button type="button" key=${l.id} class="person" aria-current=${String(l.id === id)} onClick=${() => go(`/chats/${l.id}`)}>
        <span class="r1"><b class="cut">${leadName(l)}</b><time>${when(l.last_ts)}</time></span><span class="small muted cut" lang="uk">${l.last_direction === 'out' ? 'Вы: ' : ''}${l.last_body}</span><span class="row" style="gap:6px;margin-top:3px"><${StatusBadge} s=${l.status} />${l.needs_human && html`<span class="badge warn"><${Icon} n="warn" />Ждёт вас</span>`}</span></button>`)}</div>
      ${show ? html`<div class="thread"><div class="bar2"><button type="button" class="iconbtn only-phone" aria-label="К списку" onClick=${() => go('/chats')}><${Icon} n="back" /></button><div class="grow"><h3 class="cut">${leadName(show.lead)}</h3>${show.lead.needs_human && html`<p class="small" style="color:var(--warn)">${show.lead.needs_human}</p>`}</div><a class="btn" href=${`/clients/${show.lead.id}`}>Карточка</a></div><div class="grow" style="min-height:0"><${Thread} d=${show} setD=${setD} key=${show.lead.id} /></div></div>` : html`<div class="thread blank">${id ? html`<${Loading} />` : html`<${Empty} icon="chat" title="Выберите диалог"><p>Слева все компании, с которыми начата переписка.</p><//>`}</div>`}
    </section>`;
}
