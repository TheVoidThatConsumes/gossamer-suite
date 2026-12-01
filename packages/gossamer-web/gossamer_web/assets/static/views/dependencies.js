// views/dependencies.js — dependency risk from the loaded supply-chain report
import * as C from '../components.js';
import { renderSupply } from './supply.js';

const RANK = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3, INFO: 4 };
const worst = (list) => list.map((f) => f.severity).sort((a, b) => (RANK[a] ?? 9) - (RANK[b] ?? 9))[0] || 'INFO';
const isDep = (f) => /depend|package|supply|vulnerab|sbom/i.test(`${f.category || ''} ${f.title || ''} ${f.id || ''} ${f.location || ''}`) || f.package;
const keyOf = (f) => f.package || f.dependency || f.location || f.title || 'unknown';

export function renderDependencies(state) {
  const rep = state.report;
  if (!rep) return renderSupply(state);

  const all = rep.findings || [];
  const deps = all.filter(isDep);
  const groups = {};
  deps.forEach((f) => {
    const k = keyOf(f);
    (groups[k] = groups[k] || []).push(f);
  });
  const pkgs = Object.entries(groups).map(([name, list]) => ({
    name, list, count: list.length,
    worst: worst(list),
    critical: list.filter((f) => f.severity === 'CRITICAL').length,
    high: list.filter((f) => f.severity === 'HIGH').length,
  })).sort((a, b) => (RANK[a.worst] - RANK[b.worst]) || (b.count - a.count));

  const crit = pkgs.filter((p) => p.worst === 'CRITICAL').length;
  const high = pkgs.filter((p) => p.worst === 'HIGH').length;
  const max = Math.max(1, ...pkgs.map((p) => p.count));

  const W = 760, H = 340, cx = W / 2, cy = H / 2, R = 125;
  const nodes = pkgs.map((p, i) => {
    const a = (i / Math.max(1, pkgs.length)) * Math.PI * 2 - Math.PI / 2;
    return { ...p, x: cx + Math.cos(a) * R, y: cy + Math.sin(a) * R, r: 7 + (p.count / max) * 11 };
  });
  const edges = nodes.map((n) => `<line x1="${cx}" y1="${cy}" x2="${n.x.toFixed(1)}" y2="${n.y.toFixed(1)}" stroke="var(--border)" stroke-width="1"/>`).join('');
  const balls = nodes.map((n) => {
    const col = C.SEVC[n.worst] || 'var(--info)';
    return `<g><circle cx="${n.x.toFixed(1)}" cy="${n.y.toFixed(1)}" r="${n.r.toFixed(1)}" fill="${col}" fill-opacity=".85" stroke="${col}"><title>${C.esc(n.name)} — ${n.count} finding(s), ${C.esc(n.worst)}</title></circle><text x="${n.x.toFixed(1)}" y="${(n.y + n.r + 10).toFixed(1)}" text-anchor="middle" fill="var(--muted)" font-size="9">${C.esc(n.name.length > 22 ? n.name.slice(0, 21) + '…' : n.name)}</text></g>`;
  }).join('');
  const graph = pkgs.length
    ? `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto"><circle cx="${cx}" cy="${cy}" r="34" fill="var(--panel-2)" stroke="var(--primary-t)"/><text x="${cx}" y="${cy + 4}" text-anchor="middle" fill="var(--text)" font-size="10" font-weight="700">${C.esc((rep.repo || 'repo').slice(0, 12))}</text>${edges}${balls}</svg>`
    : '<div class="empty">No dependency findings in this report.</div>';

  const rows = pkgs.map((p) => `<tr>
    <td class="ti">${C.esc(p.name)}</td><td>${C.severityBadge(p.worst)}</td>
    <td>${p.count}</td><td class="dim">${p.critical}</td><td class="dim">${p.high}</td>
    <td class="dim">${C.esc(p.list.slice(0, 3).map((f) => f.title).join(' · '))}</td>
  </tr>`).join('') || '<tr><td colspan="6" class="empty">no dependency findings</td></tr>';

  return `<div class="huntbar"><span class="dim">${C.esc(rep.repo || '')}${rep.timestamp ? ' · ' + C.esc(new Date(rep.timestamp).toLocaleString()) : ''}</span><span class="spacer"></span><a class="btn" href="#/findings">All findings</a></div>
    <div class="kpis">
      ${C.stat('Packages', pkgs.length, { accent: true })}
      ${C.stat('Critical', crit, { cls: 'crit' })}
      ${C.stat('High', high, { cls: 'high' })}
      ${C.stat('Dependency findings', deps.length, { sub: `of ${all.length}` })}
    </div>
    <div class="grid">
      ${C.panel('Dependency graph', graph)}
      ${C.panel('Risk mix', C.bars(C.SEV.map((s) => ({ key: s, count: deps.filter((f) => f.severity === s).length })).filter((x) => x.count), (i) => C.SEVC[i.key]))}
    </div>
    <div class="panel" style="padding:0"><table><thead><tr><th>Package</th><th>Worst</th><th>Findings</th><th>Critical</th><th>High</th><th>Top findings</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}
