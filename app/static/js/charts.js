// График и воронка. Цвета проверены на различимость при дальтонизме.
import { html, useRef, useState } from '/static/vendor/preact-htm.js';
import { num } from './lib.js';

export const SERIES = [['found', 'Найдено', 'var(--s1)'], ['sent', 'Отправлено', 'var(--s2)'], ['reply', 'Ответы', 'var(--s3)']];

function nice(max) {
  if (max <= 4) return 4;
  const p = 10 ** Math.floor(Math.log10(max));
  return [1, 2, 4, 5, 8, 10].map((k) => k * p).find((v) => v >= max && v % 4 === 0) || Math.ceil(max / 4) * 4;
}

export function Lines({ labels, series, future }) {
  const [at, setAt] = useState(null);
  const box = useRef();
  const W = 720, H = 236, L = 34, R = 10, T = 10, B = 26, n = labels.length;
  const top = nice(Math.max(1, ...SERIES.flatMap(([k]) => series[k])));
  const x = (i) => L + (i * (W - L - R)) / Math.max(1, n - 1), y = (v) => T + (H - T - B) * (1 - v / top);
  const last = future ?? n - 1;                          // часы, которые ещё не наступили, не рисуем
  const step = Math.ceil(n / 8);
  const move = (e) => {
    const r = box.current.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
    setAt(Math.max(0, Math.min(last, Math.round(((px - L) / (W - L - R)) * (n - 1)))));
  };
  const key = (e) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); setAt((v) => Math.max(0, Math.min(last, (v ?? last) + (e.key === 'ArrowRight' ? 1 : -1)))); }
  };
  return html`<div class="chart" ref=${box} tabindex="0" role="img" aria-label="График по дням. Стрелками можно перемещаться по точкам, полные данные есть в таблице." onPointerMove=${move} onPointerDown=${move} onPointerLeave=${() => setAt(null)} onKeyDown=${key} onBlur=${() => setAt(null)}>
    <svg viewBox=${`0 0 ${W} ${H}`} aria-hidden="true">
      ${[0, 1, 2, 3, 4].map((k) => { const v = (top / 4) * k; return html`<g key=${k}><line x1=${L} x2=${W - R} y1=${y(v)} y2=${y(v)} stroke=${k ? 'var(--grid)' : 'var(--axis)'} stroke-width="1" /><text x=${L - 8} y=${y(v) + 4} text-anchor="end">${num(v)}</text></g>`; })}
      ${labels.map((l, i) => (i % step === 0 && (i < n - step / 2 || i === n - 1)) || i === n - 1 ? html`<text key=${i} x=${x(i)} y=${H - 6} text-anchor=${i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}>${l}</text>` : null)}
      ${at !== null && html`<line x1=${x(at)} x2=${x(at)} y1=${T} y2=${H - B} stroke="var(--axis)" stroke-width="1" />`}
      ${SERIES.map(([k, , c]) => html`<path key=${k} d=${series[k].slice(0, last + 1).map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('')} fill="none" stroke=${c} stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />`)}
      ${at !== null && SERIES.map(([k, , c]) => html`<circle key=${k} cx=${x(at)} cy=${y(series[k][at])} r="4.5" fill=${c} stroke="var(--surface)" stroke-width="2" />`)}
    </svg>
    ${at !== null && html`<div class="tip" style=${`left:${(x(at) / W) * 100}%;transform:translateX(${at > n / 2 ? 'calc(-100% - 12px)' : '12px'})`}><div style="color:var(--ink-2);margin-bottom:3px">${labels[at]}</div>${SERIES.map(([k, l, c]) => html`<div key=${k}><i style=${`background:${c}`} />${l}<b>${num(series[k][at])}</b></div>`)}</div>`}
  </div>`;
}

export const Legend = () => html`<div class="legend">${SERIES.map(([k, l, c]) => html`<span key=${k}><i style=${`background:${c}`} />${l}</span>`)}</div>`;

export const Table = ({ labels, series, last }) => html`<div style="max-height:236px;overflow:auto"><table class="data"><thead><tr><th>Время</th>${SERIES.map(([k, l]) => html`<th key=${k}>${l}</th>`)}</tr></thead>
  <tbody>${labels.slice(0, last + 1).map((l, i) => html`<tr key=${i}><td>${l}</td>${SERIES.map(([k]) => html`<td key=${k}>${num(series[k][i])}</td>`)}</tr>`)}</tbody></table></div>`;

export function Funnel({ items }) {
  const max = Math.max(1, items[0].value);
  return html`<ul class="funnel">${items.map((f, i) => { const prev = i ? items[i - 1].value : 0; return html`<li key=${f.key}><span>${f.label}</span><span class="track"><i style=${`width:${(f.value / max) * 100}%`} /></span><span class="val num">${num(f.value)}${i && prev ? html`<span>${Math.round((f.value / prev) * 100)}%</span>` : ''}</span></li>`; })}</ul>`;
}
