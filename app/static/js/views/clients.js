import { html, useEffect, useState } from '/static/vendor/preact-htm.js';
import { api, go, leadName, num, plural, state, toast, useAction, useLive, when } from '../lib.js';
import { Btn, CH_ICON, Dialog, Empty, Field, Icon, Loading, Meter, Select, SiteBadge, StatusBadge } from '../ui.js';
import { LeadSheet } from './lead.js';

const contacts = (l) => ['email', 'phone', 'instagram', 'facebook', 'telegram'].filter((k) => l[k]);

export function Clients({ id }) {
  const b = state.boot;
  const [f, setF] = useState({ status: '', site: 'leads', city: '', category: '', q: '', sort: 'new', page: 1 });
  const [q, setQ] = useState(''), [adding, setAdding] = useState(false);
  useEffect(() => { const t = setTimeout(() => setF((x) => (x.q === q ? x : { ...x, q, page: 1 })), 250); return () => clearTimeout(t); }, [q]);
  const [d, , error] = useLive('/leads?' + new URLSearchParams(f));
  const pick = (k) => (v) => setF({ ...f, [k]: v, page: 1 });
  const filtered = f.status || f.city || f.category || f.q || f.site !== 'leads';
  const reset = () => { setQ(''); setF({ ...f, status: '', site: 'leads', city: '', category: '', q: '', page: 1 }); };
  return html`<header class="head"><div><h1>Клиенты</h1><p>${d ? `${num(d.total)} ${plural(d.total, 'компания', 'компании', 'компаний')}` : ' '}</p></div>
      <div class="row"><a class="btn" href="/api/export.csv" download><${Icon} n="out" />Экспорт</a><${Btn} kind="primary" icon="plus" onClick=${() => setAdding(true)}>Добавить<//></div></header>
    <div class="filters"><label class="search"><span class="sr">Поиск по клиентам</span><${Icon} n="search" /><input class="input" type="search" placeholder="Название, телефон, почта" value=${q} onInput=${(e) => setQ(e.target.value)} /></label>
      <${Select} title="Статус" value=${f.status} onChange=${pick('status')} options=${b.statuses} empty="Все статусы" />
      <${Select} title="Сайт" value=${f.site} onChange=${pick('site')} options=${[{ key: 'leads', label: 'Нужен сайт' }, ...b.sites]} empty="Все компании" />
      <${Select} title="Город" value=${f.city} onChange=${pick('city')} options=${b.cities} empty="Все города" />
      <${Select} title="Категория" value=${f.category} onChange=${pick('category')} options=${b.categories} empty="Все категории" /></div>
    <section class="card list">${error && !d ? html`<p class="err" style="padding:20px">${error}</p>` : !d ? html`<${Loading} />` : !d.items.length ? html`<${Empty} icon="users" title=${filtered ? 'Никого не нашлось' : 'Пока нет клиентов'}><p>${filtered ? 'Попробуйте изменить условия.' : 'Запустите поиск на экране «Обзор» или добавьте компанию сами.'}</p>${filtered ? html`<${Btn} onClick=${reset}>Сбросить фильтры<//>` : html`<a class="btn primary" href="/">Перейти к обзору</a>`}<//>` : html`
      <table class="crm"><colgroup><col style="width:33%" /><col style="width:17%" /><col style="width:15%" /><col style="width:23%" /><col style="width:12%" /></colgroup>
        <thead><tr><th>Компания</th><th>Сайт</th><th>Контакты</th><th>Статус переписки</th><th>Интерес</th></tr></thead>
        <tbody>${d.items.map((l) => html`<tr key=${l.id} onClick=${() => go(`/clients/${l.id}`)}>
          <td><button type="button" class="name cut" onClick=${(e) => { e.stopPropagation(); go(`/clients/${l.id}`); }}>${leadName(l)}</button><span class="small muted cut" style="display:block">${b.cities.find((c) => c.key === l.city)?.label}, ${b.categories.find((c) => c.key === l.category)?.label.toLowerCase()}${l.live ? html`, <span translate="no">Google Maps</span>` : ''}</span></td>
          <td class="c-site"><${SiteBadge} s=${l.site_status} verified=${l.verified} /></td>
          <td class="c-contacts"><span class="contacts">${contacts(l).map((k) => html`<span key=${k} title=${k === 'phone' ? 'Телефон' : k}><${Icon} n=${CH_ICON[k] || k} /></span>`)}${!contacts(l).length && html`<span class="small">нет</span>`}</span></td>
          <td class="c-status"><${StatusBadge} s=${l.status} /></td>
          <td class="c-interest">${l.last_in_at ? html`<${Meter} v=${l.interest} />` : html`<span class="muted">—</span>`}</td></tr>`)}</tbody></table>`}</section>
    ${d && d.pages > 1 && html`<nav class="pager" aria-label="Страницы"><${Btn} icon="back" disabled=${f.page <= 1} onClick=${() => setF({ ...f, page: f.page - 1 })}>Назад<//><span class="small muted num">Страница ${f.page} из ${d.pages}</span><${Btn} disabled=${f.page >= d.pages} onClick=${() => setF({ ...f, page: f.page + 1 })}>Дальше<${Icon} n="next" /><//></nav>`}
    ${id && html`<${LeadSheet} id=${id} key=${id} onClose=${() => go('/clients')} />`}
    ${adding && html`<${AddLead} onClose=${() => setAdding(false)} />`}`;
}

function AddLead({ onClose }) {
  const b = state.boot;
  const [v, setV] = useState({ name: '', city: b.settings.cities[0] || 'kyiv', category: b.settings.categories[0] || 'beauty', website: '', phone: '', email: '', instagram: '', facebook: '', telegram: '', notes: '' });
  const [busy, run] = useAction();
  const inp = (k, l, p = '', type = 'text') => html`<${Field} label=${l}><input type=${type} value=${v[k]} placeholder=${p} onInput=${(e) => setV({ ...v, [k]: e.target.value })} /><//>`;
  return html`<${Dialog} title="Новый клиент" onClose=${onClose}>${(close) => html`<h2>Новый клиент</h2>
    ${inp('name', 'Название компании')}
    <div class="two"><${Field} label="Город"><${Select} value=${v.city} onChange=${(x) => setV({ ...v, city: x })} options=${b.cities} /><//><${Field} label="Категория"><${Select} value=${v.category} onChange=${(x) => setV({ ...v, category: x })} options=${b.categories} /><//></div>
    <div class="two">${inp('phone', 'Телефон', '067 123 45 67', 'tel')}${inp('email', 'Почта', '', 'email')}</div>
    <div class="two">${inp('instagram', 'Instagram', '@имя или ссылка')}${inp('website', 'Сайт, если есть')}</div>
    <div class="row" style="justify-content:flex-end"><${Btn} onClick=${close}>Отмена<//><${Btn} kind="primary" busy=${busy} disabled=${!v.name.trim()} onClick=${() => run('add', async () => { const r = await api('/leads', v); close(); toast('Клиент добавлен'); setTimeout(() => go(`/clients/${r.id}`), 230); })}>Добавить<//></div>`}<//>`;
}
