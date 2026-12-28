import { html, useState } from '/static/vendor/preact-htm.js';
import { api, label, state, useAction, useStore } from '../lib.js';
import { Btn, Confirm, Field, Icon, Note, Seg } from '../ui.js';

function Conn({ icon, title, on, text, children, name, open, setOpen, onOff }) {
  const [ask, setAsk] = useState(false);
  return html`<section class="card conn"><span class="logo"><${Icon} n=${icon} /></span><div><h2 class="row wrap" style="gap:8px">${title}${on ? html`<span class="badge good"><${Icon} n="check" />Подключено</span>` : ''}</h2><p class="muted" style="margin-top:3px">${text}</p></div>
    <div class="act">${on ? html`<${Btn} onClick=${() => setAsk(true)}>Отключить<//>` : setOpen && html`<${Btn} kind=${open ? '' : 'primary'} onClick=${() => setOpen(!open)}>${open ? 'Свернуть' : 'Подключить'}<//>`}</div>
    ${children && html`<div class="more">${children}</div>`}
    ${ask && html`<${Confirm} title=${`Отключить ${name || title}?`} text="Сохранённый ключ или пароль будет удалён с этого компьютера." action="Отключить" onClose=${() => setAsk(false)} onYes=${onOff} />`}</section>`;
}

export function Connections() {
  const { pulse } = useStore();
  const [open, setOpen] = useState(null), [busy, run] = useAction(), [v, setV] = useState({ mode: state.boot.cloud ? 'key' : 'profile' });
  if (!pulse) return null;
  const c = pulse.connections, b = state.boot;
  const f = (k, l, hint, rest = {}) => html`<${Field} label=${l} hint=${hint}><input value=${v[k] || ''} onInput=${(e) => setV({ ...v, [k]: e.target.value })} autocomplete="off" spellcheck="false" ...${rest} /><//>`;
  const go = (name, body, msg) => run(name, async () => { await api('/connections/' + name, body); setOpen(null); setV({ mode: 'profile' }); }, msg);
  const off = (name) => () => run('off', () => api('/connections/' + name, undefined, 'DELETE'), 'Отключено');
  const t = (k) => ({ open: open === k, setOpen: (x) => setOpen(x ? k : null) });
  const domain = (v.address || '').split('@')[1], known = !domain || b.email_presets[domain];
  return html`<header class="head"><div><h1>Подключения</h1><p>Аккаунты подключаются только здесь и только вами</p></div></header>
  <div class="form">
    <${Conn} icon="db" title="Открытая база бизнесов" on=${false} text="Страницы Facebook, Microsoft и Foursquare: названия, телефоны, почта, сайты. Встроена, ключ не нужен." ><span><span class="badge good"><${Icon} n="check" />Работает</span></span><//>

    <${Conn} icon="spark" title="Claude" on=${c.claude.connected} text="Пишет сообщения, отвечает клиентам, проверяет украинский и ищет компании в интернете, на OLX и в Instagram." ...${t('claude')} onOff=${off('claude')}>
      ${c.claude.connected ? html`<p class="small muted">Сегодня потрачено примерно $${c.claude.spent.toFixed(2)} из $${pulse.limits.budget}. Лимит меняется в настройках, раздел «Расписание и контроль».</p>${pulse.errors.ai && html`<${Note} kind="bad" icon="warn">${pulse.errors.ai.message}<//>`}` : open === 'claude' && html`
        <${Seg} title="Способ входа" value=${v.mode} onChange=${(mode) => setV({ ...v, mode })} items=${[['profile', 'Вход через браузер'], ['key', 'Ключ API']]} />
        ${v.mode === 'profile' ? html`<ol class="how"><li>В Терминале установите программу входа: <code>curl -fsSL https://platform.claude.com/install/ant.sh | sh</code></li><li>Выполните <code>ant auth login</code> и подтвердите вход в браузере</li><li>Вернитесь сюда и нажмите «Проверить вход»</li></ol>` : html`<p class="small">Создайте ключ на <a href="https://platform.claude.com/keys/api-keys" target="_blank" rel="noopener noreferrer">platform.claude.com</a> и вставьте его сюда.</p>${f('key', 'Ключ API', 'Хранится зашифрованным на этом компьютере', { type: 'password', placeholder: 'sk-ant-...' })}`}
        <p class="hint">Нужен аккаунт Claude Console, он отдельный от claude.ai и оплачивается по расходу. Модель Opus 5.6 требует хранения запросов у Anthropic до 30 дней.</p>
        <div><${Btn} kind="primary" busy=${busy === 'claude'} disabled=${v.mode === 'key' && !v.key} onClick=${() => go('claude', { mode: v.mode, key: v.key || '' }, 'Claude подключён')}>${v.mode === 'key' ? 'Подключить' : 'Проверить вход'}<//></div>`}<//>

    <${Conn} icon="mail" title="Почта" on=${c.email.connected} text=${c.email.connected ? c.email.address : 'AI отправляет письма с вашего адреса и видит ответы клиентов. Остальные письма не читает.'} ...${t('email')} onOff=${off('email')}>
      ${pulse.errors.email && html`<${Note} kind="bad" icon="warn">${pulse.errors.email.message}<//>`}
      ${!c.email.connected && open === 'email' && html`<div class="two">${f('address', 'Адрес', '', { type: 'email', placeholder: 'studio@gmail.com' })}${f('password', 'Пароль приложения', '', { type: 'password' })}</div>
        <p class="hint">Обычный пароль не подойдёт. Для Gmail создайте отдельный на <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener noreferrer">странице паролей приложений</a>, для ukr.net он создаётся в настройках безопасности, раздел IMAP. Лучше завести для работы отдельный ящик.</p>
        ${!known && html`<div class="two">${f('smtp_host', 'Сервер SMTP', '', { placeholder: 'smtp.' + domain })}${f('imap_host', 'Сервер IMAP', '', { placeholder: 'imap.' + domain })}</div>`}
        <div><${Btn} kind="primary" busy=${busy === 'email'} disabled=${!v.address || !v.password || (!known && !(v.smtp_host && v.imap_host))} onClick=${() => go('email', { address: v.address, password: v.password, smtp_host: v.smtp_host || '', imap_host: v.imap_host || '' }, 'Почта подключена')}>Подключить<//></div>`}<//>

    <${Conn} icon="pin" title="Google Maps" on=${c.google.connected} text="Добавляет в поиск компании с Google Карт. Правила Google запрещают сохранять их названия и адреса, поэтому приложение хранит только идентификатор и подгружает остальное при просмотре." ...${t('google')} onOff=${off('google')}>
      ${!c.google.connected && open === 'google' && html`<ol class="how"><li>Откройте <a href="https://console.cloud.google.com/google/maps-apis/api-list" target="_blank" rel="noopener noreferrer">Google Cloud Console</a> и включите Places API (New)</li><li>Создайте ключ API и ограничьте его этим API</li><li>Вставьте ключ сюда</li></ol>${f('gkey', 'Ключ API', 'Google берёт плату за запросы сверх бесплатного объёма. Поставьте дневную квоту в консоли', { type: 'password' })}<div><${Btn} kind="primary" busy=${busy === 'google'} disabled=${!v.gkey} onClick=${() => go('google', { key: v.gkey }, 'Google Maps подключён')}>Подключить<//></div>`}<//>

    <${Conn} icon="plane" title="Telegram" on=${c.telegram.connected} text=${c.telegram.connected ? '@' + c.telegram.username : 'Уведомления о заинтересованных клиентах и ответы в ваших чатах через официального бота.'} ...${t('telegram')} onOff=${off('telegram')}>
      ${pulse.errors.telegram && html`<${Note} kind="bad" icon="warn">${pulse.errors.telegram.message}<//>`}
      ${c.telegram.connected ? html`${!c.telegram.owner ? html`<${Note} kind="blue" icon="info">Осталось связать бота с вами: <a href=${c.telegram.link} target="_blank" rel="noopener noreferrer">откройте бота</a> и нажмите «Старт».<//>` : html`<p class="small"><span class="badge good"><${Icon} n="check" />Уведомления включены</span></p>`}
          ${c.telegram.owner && (c.telegram.can_reply ? html`<p class="small"><span class="badge good"><${Icon} n="check" />Отвечает от вашего имени</span></p>` : html`<div><h3>Чтобы AI отвечал клиентам в Telegram</h3><ol class="how" style="margin-top:6px"><li>В @BotFather включите для бота Secretary Mode</li><li>В Telegram откройте настройки аккаунта, раздел для бизнеса, чат-боты, и добавьте @${c.telegram.username} с правом отвечать</li></ol></div>`)}
          <p class="hint">Первое сообщение незнакомому человеку бот отправить не может, это правило Telegram: вы отправляете его одним нажатием. Дальше AI отвечает сам, пока со времени последнего сообщения клиента не прошло 24 часа. Другие ваши чаты не сохраняются.</p>` : open === 'telegram' && html`<ol class="how"><li>Напишите <a href="https://t.me/BotFather" target="_blank" rel="noopener noreferrer">@BotFather</a> команду /newbot</li><li>Скопируйте токен, который он пришлёт, и вставьте сюда</li></ol>${f('token', 'Токен бота', '', { type: 'password' })}<div><${Btn} kind="primary" busy=${busy === 'telegram'} disabled=${!v.token} onClick=${() => go('telegram', { token: v.token.trim() }, 'Telegram подключён')}>Подключить<//></div>`}<//>

    <section class="card stack"><h2>Каналы без автоматической отправки</h2><p>Instagram, Facebook, Viber, WhatsApp и OLX не разрешают программам первыми писать незнакомым людям, за это блокируют аккаунт. Приложение не обходит этот запрет.</p><p class="muted">AI готовит и проверяет текст, одно нажатие копирует его и открывает нужный чат. Ответ клиента вставьте в диалог, и AI подготовит следующее сообщение.</p></section>
  </div>`;
}
