/* OrbitKL crowd simulation, shared by the Control Centre page and the backend agent (Node).
   simulate(P) takes a scenario (the same JSON as data/scenario.json) and returns minute-by-minute
   queues, crowds and parking from 15:00 (t = 0) to 02:00 (t = 660) for both "without" and "with" OrbitKL. */
(function (root) {
'use strict';
const pad = n => String(n).padStart(2, '0');
const hh = t => { const m = 15 * 60 + Math.round(t); return pad(Math.floor(m / 60) % 24) + ':' + pad(m % 60); };
const T = 660;
const KEYS = ['bj', 'sp', 'hub', 'eh'];
const toT = s => { let [h, m] = s.split(':').map(Number); if (h < 12) h += 24; return (h * 60 + m) - 15 * 60; };
const gauss = (t, mu, sd) => Math.exp(-((t - mu) ** 2) / (2 * sd * sd));
function norm(a) { const s = a.reduce((x, y) => x + y, 0) || 1; return a.map(v => v / s); }
/* natural minute-to-minute variation: smooth waves plus a little jitter, seeded so every run is the same */
function wobble(seed, amp) {
  let s = seed >>> 0; const r = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  const ph = [r() * 6.283, r() * 6.283, r() * 6.283], per = [9 + r() * 6, 4 + r() * 3, 23 + r() * 10];
  return Array.from({length: T + 1}, (_, t) => 1 + amp * (0.45 * Math.sin(6.283 * t / per[0] + ph[0]) + 0.3 * Math.sin(6.283 * t / per[1] + ph[1]) + 0.25 * Math.sin(6.283 * t / per[2] + ph[2]) + 0.35 * (r() * 2 - 1)));
}

function simulate(P) {
  const tm = {open: toT(P.times.gatesOpen), start: toT(P.times.showStart), end: toT(P.times.showEnd), last: toT(P.times.lastTrain)};
  const att = P.tickets * (1 - P.noShow);
  const ms0 = P.modeShare;
  const wA = wobble(11, 0.22), wD = wobble(29, 0.16);
  const mix = (a, b, f) => { const A = norm(a), B = norm(b); return A.map((v, i) => v * (1 - f) + B[i] * f); };
  const late = Array.from({length: T + 1}, (_, t) => t >= tm.start && t < tm.start + 50 ? wA[t] : 0);
  const arr = mix(Array.from({length: T + 1}, (_, t) => t > tm.start + 20 ? 0 : (0.07 * gauss(t, tm.open - 40, 40) + 0.93 * gauss(t, tm.start - 70, 42)) * wA[t]), late, 0.02).map(v => v * att);
  const dlTrans = Object.values(P.lrtTransfer);
  const deadlines = [toT('23:30'), toT('00:00'), tm.last];
  const early = t => 0.05 * gauss(t, tm.end - 25, 10);
  const trickle = Array.from({length: T + 1}, (_, t) => t > tm.start + 20 && t < tm.end - 10 ? wD[t] * (0.6 + 0.4 * (t - tm.start) / (tm.end - tm.start)) : 0);
  const leave = a => mix(a, trickle, 0.02);
  const lead = t => t < tm.start + 20;
  const prof = {
    without: leave(Array.from({length: T + 1}, (_, t) => lead(t) ? 0 : (early(t) + 0.95 * gauss(t, tm.end + 8, 9)) * wD[t])),
    with: leave(Array.from({length: T + 1}, (_, t) => lead(t) ? 0 : (early(t) + P.waveShare.reduce((s, w, i) => s + w * gauss(t, tm.end + P.waves[i] + 3, 3.5), 0)) * wD[t]))
  };
  const classProf = {
    without: [prof.without, prof.without, prof.without],
    with: [
      leave(Array.from({length: T + 1}, (_, t) => lead(t) ? 0 : (early(t) * 0.4 + gauss(t, tm.end + P.waves[0] + 3, 3.5)) * wD[t])),
      leave(Array.from({length: T + 1}, (_, t) => lead(t) ? 0 : (early(t) * 0.4 + 0.5 * gauss(t, tm.end + P.waves[0] + 3, 3.5) + 0.5 * gauss(t, tm.end + P.waves[1] + 3, 3.5)) * wD[t])),
      leave(Array.from({length: T + 1}, (_, t) => lead(t) ? 0 : (early(t) + P.waveShare.slice(1).reduce((s, w, i) => s + w * gauss(t, tm.end + P.waves[i + 1] + 3, 3.5), 0)) * wD[t]))
    ]
  };
  /* gates */
  const gateCap = P.gateRate * 5;
  let gq = 0, adm = 0;
  const gateQ = [], admitted = [];
  for (let t = 0; t <= T; t++) {
    gq += arr[t];
    const a = t >= tm.open ? Math.min(gq, gateCap) : 0;
    gq -= a; adm += a; gateQ.push(gq); admitted.push(adm);
  }
  /* background traffic on the same roads (share of road capacity): office rush and school dismissals */
  const B = P.background || {};
  const offPk = toT(B.officePeak || '18:00'), offL = B.officeLoad != null ? B.officeLoad : 0.6;
  const schEnds = (B.schoolEnds || ['17:20', '18:20']).map(toT), schL = B.schoolLoad != null ? B.schoolLoad : 0.35;
  const base = t => 0.08 * (t < toT('22:00') ? 1 : Math.max(0.25, 1 - (t - toT('22:00')) / 120));
  const bg = {
    office: Array.from({length: T + 1}, (_, t) => base(t) + offL * gauss(t, offPk, 50)),
    school: Array.from({length: T + 1}, (_, t) => schL * Math.max(...schEnds.map(e => gauss(t, e + 10, 15))))
  };
  /* there is always someone about; a little less late at night */
  const lateF = t => t < toT('22:00') ? 1 : Math.max(0.25, 1 - (t - toT('22:00')) / 180);
  const about = (seed, lo, hi) => { const w = wobble(seed, 0.35); return Array.from({length: T + 1}, (_, t) => Math.max(1, (lo + (hi - lo) * lateF(t)) * w[t])); };
  { const g = about(59, 4, 14); for (let t = 0; t <= T; t++) gateQ[t] += g[t]; }   /* stewards and stragglers at the gates */
  const out = {tm, att, arr, gateQ, admitted, deadlines, bg, modes: {}};
  for (const m of ['without', 'with']) {
    const d = prof[m];
    const ms = {...ms0};
    if (m === 'with' && P.shuttleShift) { const sft = Math.min(ms['LRT'], P.shuttleShift); ms['LRT'] -= sft; ms['Shuttle & bus'] += sft; }
    let exCum = 0;
    const inside = [], exits = [];
    for (let t = 0; t <= T; t++) { exCum += att * d[t]; exits.push(att * d[t]); inside.push(Math.max(0, admitted[t] - exCum)); }
    const R = att * ms['LRT'];
    const res = {inside, exits, dep: {}};
    let missed = 0, stranded = 0;
    const risk = new Array(T + 1).fill(0);
    /* Bukit Jalil (SP17) and Sri Petaling (SP18) share the same trains. City-bound trains (to Sentul Timur) reach
       Sri Petaling first; trains to Putra Heights reach Bukit Jalil first. The second station only gets the space left.
       Trains every 4 min in the evening peak, 6 min during the show and 4 min for the post-concert special service.
       Train size comes from the line's design capacity of 24,000 passengers an hour to Bukit Jalil (1,200 per train every 3 min). */
    const Ln = P.line || {};
    const trainCap = Ln.trainCap || 1200, cityDirect = Ln.cityShareDirect != null ? Ln.cityShareDirect : 0.5;
    const headway = t => t < toT('20:00') ? 4 : t < tm.end - 30 ? 6 : 4;
    /* how full trains already are when they get here, from riders further along the line */
    const loadOn = {N: t => 0.08 + 0.10 * gauss(t, toT('18:30'), 60), S: t => 0.12 + 0.45 * gauss(t, toT('18:15'), 55)};
    const ST = ['bj', 'sp'], DIRS = ['N', 'S'], order = {N: ['sp', 'bj'], S: ['bj', 'sp']};
    const dirShare = c => c < 2 ? {N: 1, S: 0} : {N: cityDirect, S: 1 - cityDirect};
    const st = {};
    for (const k of ST) st[k] = {
      node: P.nodes[k], split: {N: (P.lrtSplit[m].N || P.lrtSplit[m])[k] || 0, S: (P.lrtSplit[m].S || P.lrtSplit[m])[k] || 0}, q: {N: [0, 0, 0], S: [0, 0, 0]}, qc: {N: 0, S: 0}, passed: [false, false, false],
      A: [], Q: [], W: [], dep: [], EQ: [], QC: [], rate: {N: trainCap / 4, S: trainCap / 4}, inbound: 0, eq: 0, joined: {N: [], S: []}, boarded: {N: [], S: []}, jn: {N: 0, S: 0}, bd: {N: 0, S: 0},
      /* arriving fans leave the platform through escalators and faregates at a limited rate */
      egress: P.nodes[k].egress || (k === 'bj' ? 240 : 200), inShare: k === 'bj' ? 0.92 : 0.08,
      commute: (() => {
        /* everyday riders boarding here, scaled to a normal day's departures from data.gov.my when given */
        const rawC = t => (k === 'bj' ? 3 : 9) + (k === 'bj' ? 9 : 18) * gauss(t, toT('18:15'), 50);
        const CM = P.commuters || {};
        let cScale = 1;
        if (CM[k]) { let s = 0; for (let t = 0; t <= T; t++) s += rawC(t) * wA[(t + 5) % (T + 1)]; cScale = CM[k] * (CM.eveningShare != null ? CM.eveningShare : 0.45) / s; }
        return t => rawC(t) * cScale;
      })()
    };
    let nextTrain = 1;
    for (let t = 0; t <= T; t++) {
      const train = t >= nextTrain && t <= tm.last, h = headway(t);
      if (train) nextTrain = t + h;
      for (const k of ST) {
        const s = st[k]; let aTot = 0, dTot = 0;
        const cm = s.commute(t) * wA[(t + 5) % (T + 1)]; s.qc.N += cm / 2; s.qc.S += cm / 2; s.jn = {N: cm / 2, S: cm / 2}; s.bd = {N: 0, S: 0};
        s.inbound += arr[t] * ms['LRT'] * s.inShare;
        for (let c = 0; c < 3; c++) {
          const ta = t - s.node.walk;
          const ds = dirShare(c);
          for (const d of DIRS) {
            const share = R * s.split[d] * dlTrans[c] * ds[d], ad = ta >= 0 ? share * classProf[m][c][ta] : 0;
            dTot += share * classProf[m][c][t]; aTot += ad; s.jn[d] += ad;
            if (!ad) continue;
            if (s.passed[c] && c < 2) { missed += ad; risk[t] += ad; s.q[d][2] += ad; } else s.q[d][c] += ad;
          }
        }
        for (let c = 0; c < 2; c++) if (!s.passed[c] && t >= deadlines[c]) {
          s.passed[c] = true;
          for (const d of DIRS) { missed += s.q[d][c]; risk[t] += s.q[d][c]; s.q[d][2] += s.q[d][c]; s.q[d][c] = 0; }
        }
        if (train) { s.eq += s.inbound; s.inbound = 0; }
        s.eq = Math.max(0, s.eq - s.egress);
        s.aT = aTot; s.dT = dTot;
      }
      /* people also have to get down the stairs and escalators to each platform between trains (one platform per direction) */
      const reach = {};
      if (train) for (const k of ST) { const per = (st[k].node.svc || (k === 'bj' ? 350 : 300)) * h; reach[k] = {N: per, S: per}; }
      if (train) for (const d of DIRS) {
        let space = trainCap * (1 - loadOn[d](t));
        for (const k of order[d]) {
          const s = st[k], q = s.q[d];
          let can = Math.min(space, reach[k][d]);
          const start = can;
          s.rate[d] = 0.5 * s.rate[d] + 0.5 * can / h;
          { const b = Math.min(s.qc[d], can); s.qc[d] -= b; can -= b; }
          const tot = q[0] + q[1] + q[2];
          if (m === 'with') { for (let c = 0; c < 3 && can > 0; c++) { const b = Math.min(q[c], can); q[c] -= b; can -= b; } }
          else if (tot > 0) { const f = Math.min(1, can / tot); for (let c = 0; c < 3; c++) q[c] -= q[c] * f; can -= tot * f; }
          space -= start - can; s.bd[d] += start - can;
        }
      }
      for (const k of ST) {
        const s = st[k];
        if (t > tm.last) s.qc.N = s.qc.S = 0;
        const left = d => s.q[d][0] + s.q[d][1] + s.q[d][2];
        if (t === tm.last) { const l = left('N') + left('S'); stranded += l; risk[t] += l; }
        const qcs = s.qc.N + s.qc.S;
        const w = Math.max(...DIRS.map(d => (left(d) + s.qc[d]) / Math.max(10, s.rate[d])));
        s.A.push(s.aT); s.Q.push(left('N') + left('S') + qcs + s.eq); s.W.push(Math.min(180, w)); s.dep.push(s.dT); s.EQ.push(s.eq); s.QC.push(qcs);
        for (const d of DIRS) { s.joined[d].push(s.jn[d]); s.boarded[d].push(s.bd[d]); }
      }
    }
    /* wait = how long someone who joins the queue now stands there before everyone ahead of them has boarded;
       worked out for each direction, and the card shows the longer of the two */
    for (const k of ST) {
      const s = st[k];
      const waitDir = d => {
        const out = [], cj = [], cb = []; let a = 0, b = 0;
        for (let t = 0; t <= T; t++) { a += s.joined[d][t]; b += s.boarded[d][t]; cj.push(a); cb.push(b); }
        let j = 0;
        for (let t = 0; t <= T; t++) {
          if (t > tm.last) { out.push(0); continue; }
          while (j <= T && cb[j] < cj[t] - 0.5) j++;
          j = Math.max(j, t);
          out.push(j > tm.last ? tm.last - t : j - t);
        }
        return out;
      };
      const wN = waitDir('N'), wS = waitDir('S');
      for (let t = 0; t <= T; t++) s.W[t] = Math.max(wN[t], wS[t]);
      res[k] = {A: s.A, Q: s.Q, W: s.W, EQ: s.EQ, QC: s.QC, peak: Math.max(...s.Q), maxW: Math.max(...s.W)}; res.dep[k] = s.dep;
    }
    let acc = 0;
    res.risk = risk.map(v => (acc += v));
    res.missed = missed; res.stranded = stranded;
    for (const k of ['hub', 'eh']) {
      const node = P.nodes[k], V = att * (k === 'hub' ? ms['Shuttle & bus'] : ms['E-hailing']), svc = node.svc[m];
      let q = 0; const A = [], Q = [], W = [], S = [], dep = [];
      /* before the show, arriving fans are dropped off here and walk on: buses unload every 2 min, cars every minute */
      const inMode = k === 'hub' ? ms0['Shuttle & bus'] : ms0['E-hailing'], batch = k === 'hub' ? 2 : 1;
      let drop = 0, dwell = 0;
      for (let t = 0; t <= T; t++) {
        drop += arr[t] * inMode;
        if (t % batch === 0) { dwell = drop * (k === 'hub' ? 1.6 : 1); drop = 0; } else dwell *= 0.45;
        const ta = t - node.walk, a = ta >= 0 ? V * d[ta] : 0;
        const s = Math.min(q + a, svc); q = q + a - s;
        let pipe = 0; for (let j = 0; j < 5 && t - j >= 0; j++) pipe += S[t - j] !== undefined ? S[t - j] : s;
        A.push(a); Q.push(q + pipe + dwell); W.push(q / svc + (s > 0 ? 2.5 : 0)); S.push(s); dep.push(V * d[t]);
      }
      res[k] = {A, Q, W, S, peak: Math.max(...Q), maxW: Math.max(...W)};
      res.dep[k] = dep;
    }
    const people = att * ms['Car'], pp = 2.4;
    let cq = 0; const CQ = [], load = [], OUT = [];
    for (let t = 0; t <= T; t++) {
      const ta = t - 6, a = ta >= 0 ? people * d[ta] / pp : 0;
      cq += a; const out2 = Math.min(cq, P.carExit[m]); cq -= out2;
      const arrive = arr[t] * (ms0['Car'] / pp + ms0['E-hailing'] / 1.8 + ms0['Shuttle & bus'] / 40);
      const leave = out2;
      CQ.push(cq); load.push((arrive + leave) / P.roadCap); OUT.push(out2);
    }
    res.car = {Q: CQ, peak: Math.max(...CQ), load};
    /* parking: arriving drivers fill the on-site car parks in proportion to the free lots; once they are full the rest park
       off-site (MRANTI Park, Park & Ride, the roadside). Leaving cars empty every lot in proportion to what is parked there. */
    const CPK = (P.carParks || []).filter(c => c.lots > 0), lots = CPK.map(c => m === 'with' && c.hubInPlan ? 0 : c.lots);
    const occ = CPK.map(() => []), offsite = [], onsite = [];
    let o = CPK.map(() => 0), ov = 0;
    for (let t = 0; t <= T; t++) {
      let rem = arr[t] * ms0['Car'] / pp;
      const free = lots.reduce((s, l, i) => s + Math.max(0, l - o[i]), 0);
      if (free > 0) { const put = Math.min(rem, free); o = o.map((v, i) => v + put * Math.max(0, lots[i] - v) / free); rem -= put; }
      ov += rem;
      const tot = o.reduce((s, v) => s + v, 0) + ov;
      if (tot > 0) { const k = Math.min(1, OUT[t] / tot); o = o.map(v => v * (1 - k)); ov *= 1 - k; }
      o.forEach((v, i) => occ[i].push(v)); offsite.push(ov); onsite.push(o.reduce((s, v) => s + v, 0));
    }
    res.parks = {ids: CPK.map(c => c.id), lots, occ, offsite, onsite, total: lots.reduce((s, l) => s + l, 0)};
    res.ms = ms;
    res.dep.car = Array.from({length: T + 1}, (_, t) => people * d[t]);
    res.dep.walk = Array.from({length: T + 1}, (_, t) => att * ms['Walk'] * d[t]);
    const precinct = [];
    for (let t = 0; t <= T; t++) precinct.push(inside[t] + gateQ[t] + res.bj.Q[t] - res.bj.QC[t] + res.sp.Q[t] - res.sp.QC[t] + res.hub.Q[t] + res.eh.Q[t] + res.car.Q[t] * pp);
    res.precinct = precinct;
    let cleared = T;
    for (let t = tm.end + 20; t <= T; t++) if (precinct[t] < 300) { cleared = t; break; }
    res.cleared = cleared;
    /* nobody there is never quite true: station staff and passers-by, marshals and drivers at the shuttle hub, shoppers
       calling cars at Endah Parade, the crew in the stadium, staff and vendor cars in the car parks, a few cars always on
       the roadside. Added after the clear-out time is worked out, which counts fans only. */
    const amb = {bj: about(41, 4, 18), sp: about(43, 5, 22), hub: about(47, 3, 10), eh: about(53, 5, 30)};
    for (const k in amb) { res[k].Q = res[k].Q.map((v, t) => v + amb[k][t]); res[k].peak = Math.max(...res[k].Q); }
    const crew = Array.from({length: T + 1}, (_, t) => Math.round((t < tm.end + 30 ? 1500 : 800) * (1 + 0.05 * (wA[t] - 1))));
    res.inside = res.inside.map((v, t) => v + crew[t]);
    res.precinct = res.precinct.map((v, t) => v + crew[t] + amb.bj[t] + amb.sp[t] + amb.hub[t] + amb.eh[t]);
    {
      const PK = res.parks, road = about(61, 12, 40);
      PK.occ = PK.occ.map((a, i) => a.map(v => Math.min(PK.lots[i], v + Math.round(PK.lots[i] * 0.03))));
      PK.onsite = PK.onsite.map((_, t) => PK.occ.reduce((s, a) => s + a[t], 0));
      PK.offsite = PK.offsite.map((v, t) => v + road[t]);
    }
    out.modes[m] = res;
  }
  return out;
}

const api = {pad, hh, T, KEYS, toT, gauss, norm, wobble, simulate};
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else root.OKLSim = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
