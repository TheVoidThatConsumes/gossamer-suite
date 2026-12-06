// views/network.js — topology-first network operations
import * as C from '../components.js';

const B = (a) => (a && a.buckets) || [];
const V = (a) => (a && a.value) || 0;
const PRIVATE = /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|127\.|169\.254\.|fe80|fc|fd)/i;
const internal = (value) => PRIVATE.test(String(value || ''));
const clip = (v, n) => {
  const s = String(v ?? '');
  return s.length > n ? s.slice(0, n - 1) + '…' : s;
};

const KIND_LABEL = {
  endpoint: 'Endpoint',
  service: 'Service',
  cloud: 'Internet / cloud',
  alert: 'Alert source',
  center: 'Monitored network',
};

function nodeAttrs(n) {
  return `data-net-node="1" data-net-kind="${C.esc(n.kind)}" data-net-value="${C.esc(n.value)}" data-net-label="${C.esc(n.label)}" data-net-count="${C.esc(n.count)}" data-net-sub="${C.esc(n.sub)}" tabindex="0" role="button" aria-label="${C.esc(n.label)}, ${C.esc(n.count)} events"`;
}

function nodeSvg(n, x, y, w = 160, h = 48, center = false) {
  const dark = center;
  const label = clip(n.label, 23);
  const sub = clip(n.sub, 31);
  return `<g class="net-node ${n.kind}${dark ? ' center' : ''}" ${nodeAttrs(n)}>
    <rect class="net-node-box" x="${x}" y="${y}" width="${w}" height="${h}" rx="8"/>
    <circle class="net-node-dot" cx="${x + 15}" cy="${y + h / 2}" r="4"/>
    <text class="net-node-label" x="${x + 27}" y="${y + 20}">${C.esc(label)}</text>
    <text class="net-node-sub" x="${x + 27}" y="${y + 35}">${C.esc(sub)}</text>
    <text class="net-node-count" x="${x + w - 12}" y="${y + 20}" text-anchor="end">${C.esc(n.count)}</text>
  </g>`;
}

function edgePath(x1, y1, x2, y2) {
  const mid = (x1 + x2) / 2;
  return `M${x1.toFixed(1)} ${y1.toFixed(1)} C${mid.toFixed(1)} ${y1.toFixed(1)}, ${mid.toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
}

function topology(model) {
  const W = 920, H = 560;
  const cy = 280;
  const leftX = 35, rightX = W - 195;
  const centerX = W / 2 - 105;
  const n = Math.max(1, model.endpoints.length);
  const ys = model.endpoints.map((_, i) => n === 1 ? cy : 120 + i * (280 / (n - 1)));
  const sn = Math.max(1, model.services.length);
  const sys = model.services.map((_, i) => sn === 1 ? cy : 120 + i * (280 / (sn - 1)));
  const max = Math.max(1, ...model.endpoints.map((e) => e.count), ...model.services.map((s) => s.count));

  let edges = '';
  let nodes = '';
  model.endpoints.forEach((e, i) => {
    const y = ys[i] + 24;
    const w = 1.1 + (e.count / max) * 2.1;
    const attack = model.attack && model.attack.src === e.value;
    edges += `<path class="net-edge${attack ? ' attack' : ''}" d="${edgePath(leftX + 160, y, centerX, cy)}" stroke-width="${w.toFixed(1)}" marker-end="url(#netArrow${attack ? 'Attack' : ''})"><title>${C.esc(e.label)} to monitored network: ${e.count} events</title></path>`;
    edges += `<text class="net-edge-label" x="${leftX + 205}" y="${y - 6}">${e.count}</text>`;
    nodes += nodeSvg(e, leftX, ys[i]);
  });
  model.services.forEach((s, i) => {
    const y = sys[i] + 24;
    const w = 1.1 + (s.count / max) * 2.1;
    const attack = model.attack && model.attack.dst === s.value;
    edges += `<path class="net-edge${attack ? ' attack' : ''}" d="${edgePath(centerX + 210, cy, rightX, y)}" stroke-width="${w.toFixed(1)}" marker-end="url(#netArrow${attack ? 'Attack' : ''})"><title>Monitored network to ${C.esc(s.label)}: ${s.count} events</title></path>`;
    edges += `<text class="net-edge-label" x="${rightX - 45}" y="${y - 6}">${s.count}</text>`;
    nodes += nodeSvg(s, rightX, sys[i]);
  });

  // Cloud/intake and alert egress
  if (model.cloud.count > 0) {
    edges += `<path class="net-edge" d="M${W / 2} 88 C${W / 2} 140, ${W / 2} 200, ${W / 2} 248" stroke-width="${(1.1 + (model.cloud.count / max) * 1.8).toFixed(1)}" marker-end="url(#netArrow)"><title>${C.esc(model.cloud.label)}: ${model.cloud.count} events</title></path>`;
    nodes += nodeSvg(model.cloud, W / 2 - 90, 40, 180, 48);
  }
  if (model.alerts.count > 0) {
    edges += `<path class="net-edge attack" d="M${W / 2} 486 C${W / 2} 430, ${W / 2} 370, ${W / 2} 312" stroke-width="2" marker-end="url(#netArrowAttack)"><title>${C.esc(model.alerts.label)}: ${model.alerts.count} alerts</title></path>`;
    nodes += nodeSvg(model.alerts, W / 2 - 100, 486, 200, 48);
  }
  nodes += nodeSvg(model.center, centerX, cy - 32, 210, 64, true);

  if (model.attack && model.attack.src && model.attack.dst) {
    const ei = model.endpoints.findIndex((e) => e.value === model.attack.src);
    const si = model.services.findIndex((s) => s.value === model.attack.dst);
    if (ei >= 0 && si >= 0) {
      const ey = ys[ei] + 24, sy = sys[si] + 24;
      edges += `<path class="net-edge attack-path" d="${edgePath(leftX + 160, ey, rightX, sy)}" stroke-width="2" stroke-dasharray="6 5"><title>${C.esc(model.attack.signature)}</title></path>`;
      edges += `<text class="net-attack-label" x="${W / 2}" y="${Math.min(ey, sy) - 14}" text-anchor="middle">observed attack path</text>`;
    }
  }

  return `<svg class="net-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Network topology: connected endpoints, monitored network, services, and alert path">
    <defs>
      <marker id="netArrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8Z" fill="var(--border-strong)"/></marker>
      <marker id="netArrowAttack" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8Z" fill="var(--danger)"/></marker>
    </defs>
    <g class="net-grid" aria-hidden="true">${Array.from({ length: 15 }, (_, i) => `<line x1="0" y1="${i * 40}" x2="${W}" y2="${i * 40}"/><line x1="${i * 66}" y1="0" x2="${i * 66}" y2="${H}"/>`).join('')}</g>
    <g class="net-edges">${edges}</g>
    <g class="net-nodes">${nodes}</g>
  </svg>`;
}

function liveSignals(alerts) {
  const hits = (alerts && alerts.hits) || [];
  if (!hits.length) return C.empty('No network alerts in this window.');
  return hits.slice(0, 7).map((ev, i) => {
    const d = ev.data || {};
    const a = d.alert || {};
    const label = a.severity_label || 'INFO';
    const when = ev.timestamp ? new Date(ev.timestamp).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }) : '';
    return `<div class="net-signal" data-net-alert="${i}" tabindex="0" role="button" title="Open alert detail">
      <div class="net-signal-top">${C.severityBadge(label)}<span class="net-signal-time">${C.esc(when)}</span></div>
      <div class="net-signal-title">${C.esc(clip(a.signature || 'Network alert', 54))}</div>
      <div class="net-signal-path">${C.esc([d.src_ip, d.dest_ip].filter(Boolean).join(' → ') || ev.host || '')}</div>
    </div>`;
  }).join('');
}

export function renderNetwork(state) {
  const pageHead = () => C.pagehead(
    'Monitor',
    'Network',
    'Connected devices, services, and the paths between them. Click a node for details; hunt only when you choose to pivot.',
    '<a class="btn" href="#/events">Open event explorer</a><a class="btn" href="#/hunting?type=flow">Hunt flows</a>',
  );
  const res = state.network && state.network.data;
  if (!res) {
    return pageHead() + (state.network && state.network.error
      ? C.callout('bad', 'Network telemetry could not be loaded', C.esc(state.network.error))
      : C.loading('Loading network topology…'));
  }
  const agg = res.aggregations || {};
  const total = res.total || 0;
  const hits = res.hits || [];
  const sampleTotal = hits.length;
  const sampleTop = (pick, size = 12) => {
    const counts = new Map();
    hits.forEach((ev) => {
      const raw = pick(ev);
      const value = Array.isArray(raw) ? raw[0] : raw;
      if (value === undefined || value === null || value === '') return;
      counts.set(value, (counts.get(value) || 0) + 1);
    });
    return [...counts.entries()].map(([key, count]) => ({ key, count }))
      .sort((a, b) => b.count - a.count).slice(0, size);
  };
  const types = B(agg.types);
  const src = sampleTop((ev) => ev.data && ev.data.src_ip);
  const dst = sampleTop((ev) => ev.data && ev.data.dest_ip);
  const ports = sampleTop((ev) => ev.data && ev.data.dest_port, 10);
  const dns = sampleTop((ev) => ev.data && ev.data.dns && (ev.data.dns.query || (ev.data.dns.queries && ev.data.dns.queries[0] && ev.data.dns.queries[0].rrname)), 10);
  const sni = sampleTop((ev) => ev.data && ev.data.tls && ev.data.tls.sni, 10);
  const hosts = B(agg.hosts).length ? B(agg.hosts) : sampleTop((ev) => ev.host, 12);
  const srcCard = new Set(src.map((x) => x.key)).size;
  const dstCard = new Set(dst.map((x) => x.key)).size;
  const hostCard = V(agg.host_card) || new Set(hits.map((ev) => ev.host).filter(Boolean)).size;
  const alerts = (state.network && state.network.alerts) || { hits: [], total: 0, aggregations: {} };
  const alertTotal = alerts.total || 0;
  const alertSev = (alerts.aggregations && alerts.aggregations.severity && alerts.aggregations.severity.buckets) || [];

  const endpoints = src.slice(0, 4).map((x) => ({
    kind: 'endpoint', value: x.key, label: x.key, count: x.count,
    sub: `${internal(x.key) ? 'internal' : 'external'} · ${x.count} events`,
  }));
  const serviceMap = new Map();
  const addService = (value, kind, count) => {
    if (!value) return;
    const key = String(value);
    const prev = serviceMap.get(key);
    if (prev) prev.count += count;
    else serviceMap.set(key, { kind: 'service', value: key, label: key, count, serviceKind: kind });
  };
  sni.forEach((x) => addService(x.key, 'TLS', x.count));
  dns.forEach((x) => addService(x.key, 'DNS', x.count));
  dst.filter((x) => !internal(x.key)).forEach((x) => addService(x.key, 'IP', x.count));
  if (serviceMap.size < 4) ports.forEach((x) => addService(`port ${x.key}`, 'PORT', x.count));
  const services = [...serviceMap.values()]
    .sort((a, b) => b.count - a.count)
    .slice(0, 4)
    .map((s) => ({ ...s, sub: `${s.serviceKind} · ${s.count} events` }));

  const publicCount = dst.filter((x) => !internal(x.key)).reduce((a, x) => a + x.count, 0);
  const alertHit = (alerts.hits || []).map((ev) => {
    const d = ev.data || {}; const a = d.alert || {};
    return { src: d.src_ip || '', dst: d.dest_ip || '', signature: a.signature || 'Network alert' };
  }).find((x) => x.src && x.dst);
  const model = {
    endpoints,
    services,
    attack: alertHit || null,
    center: {
      kind: 'center', value: hosts[0] && hosts[0].key || 'monitored network',
      label: hosts[0] && hosts[0].key || 'Monitored network',
      count: total, sub: `${hostCard} hosts · ${srcCard} sources`,
    },
    cloud: {
      kind: 'cloud', value: 'Internet / cloud', label: 'Internet / Cloud',
      count: publicCount, sub: `${publicCount} public flows`,
    },
    alerts: {
      kind: 'alert', value: 'network-alerts', label: 'Network alerts',
      count: alertTotal, sub: `${alertTotal} in window`,
    },
  };

  const talkers = src.length ? src.slice(0, 8) : hosts.slice(0, 8).map((h) => ({ key: h.key, count: h.count }));
  const talkerRows = talkers.map((x, i) => {
    const share = sampleTotal ? Math.round((x.count / sampleTotal) * 100) : 0;
    return `<tr data-net-node="1" data-net-kind="endpoint" data-net-value="${C.esc(x.key)}" data-net-label="${C.esc(x.key)}" data-net-count="${C.esc(x.count)}" data-net-sub="${C.esc(`${share}% of network events`)}" tabindex="0" title="Open network entity">
      <td class="dim">${String(i + 1).padStart(2, '0')}</td>
      <td class="ti mono"><span class="cell-truncate">${C.esc(x.key)}</span></td>
      <td class="num">${x.count}</td>
      <td class="num">${share}%</td>
      <td><span class="badge ${internal(x.key) ? 's-LOW' : 's-INFO'}">${internal(x.key) ? 'internal' : 'external'}</span></td>
    </tr>`;
  }).join('') || '<tr><td colspan="5" class="empty">no source traffic in this window</td></tr>';

  const serviceBars = services.length
    ? services.map((s) => ({ key: s.label, count: s.count }))
    : ports;
  const dnsBars = dns.length ? dns : ports;
  const tlsBars = sni.length ? sni : ports;

  return `${pageHead()}
    <div class="kpis">
      ${C.stat('Network events', total, { accent: true, href: '#/events', sub: 'flow · DNS · HTTP · TLS · SSH' })}
      ${C.stat('Connected systems', hostCard, { sub: 'hosts in window' })}
      ${C.stat('Unique sources', srcCard, { sub: 'sampled recent' })}
      ${C.stat('Network alerts', alertTotal, { cls: alertTotal ? 'crit' : '', href: '#/alerts', sub: alertSev.length ? 'in selected window' : 'none in window' })}
    </div>

    <div class="network-main">
      <section class="panel topo-panel">
        <div class="panel-head">
          <h3>Data flow topology</h3>
          <div class="net-legend" aria-label="Topology legend">
            <span><i class="net-key endpoint"></i>endpoint</span>
            <span><i class="net-key service"></i>service</span>
            <span><i class="net-key cloud"></i>cloud</span>
            <span><i class="net-key alert"></i>alerts</span>
            <span><i class="net-key attack"></i>attack path</span>
          </div>
        </div>
        <div class="topology-wrap">${topology(model)}</div>
        <div class="topology-foot"><span>Click any node or talker for its details.</span><span>Latest ${sampleTotal} network events · ${dest_count(dstCard)} destinations · ${services.length ? services.length + ' services shown' : 'no service labels'}</span></div>
      </section>

      <aside class="panel net-feed">
        <div class="panel-head"><h3>Live network signals</h3><div class="panel-action"><a href="#/alerts">All alerts</a></div></div>
        ${alertHit ? `<div class="net-attack-callout"><span class="net-attack-kicker">Observed attack path</span><b>${C.esc(clip(alertHit.signature, 48))}</b><span>${C.esc(alertHit.src)} → ${C.esc(alertHit.dst)}</span></div>` : ''}
        <div class="net-signals">${liveSignals(alerts)}</div>
      </aside>
    </div>

    <div class="grid">
      ${C.panel('Top talkers', `<table><thead><tr><th>#</th><th>Endpoint</th><th>Events</th><th>Share</th><th>Class</th></tr></thead><tbody>${talkerRows}</tbody></table>`, '', '<span class="table-hint">Sampled recent traffic · click a row</span>')}
      ${C.panel('Services and destinations', serviceBars.length ? C.bars(serviceBars, (i) => i.key && /^port /.test(i.key) ? 'var(--v2)' : 'var(--sc-accent)') : C.empty('no service labels'), '', '<a href="#/hunting?type=tls">Hunt services</a>')}
    </div>
    <div class="grid">
      ${C.panel('DNS queries', C.bars(dnsBars, 'var(--primary)'), '', '<a href="#/hunting?type=dns">Hunt DNS</a>')}
      ${C.panel('TLS SNI', C.bars(tlsBars, 'var(--sc-accent)'), '', '<a href="#/hunting?type=tls">Hunt TLS</a>')}
      ${C.panel('Traffic mix', C.donut(types))}
    </div>`;
}

function dest_count(n) {
  return n || 0;
}
