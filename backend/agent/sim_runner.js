/* Runs the shared OrbitKL simulation for a list of scenarios and prints the headline metrics.
   stdin: JSON array of scenarios (same shape as data/scenario.json). stdout: JSON array of metrics. */
const S = require('../../sim/okl-sim.js');

let input = '';
process.stdin.on('data', d => { input += d; });
process.stdin.on('end', () => {
  const out = JSON.parse(input).map(P => {
    const r = S.simulate(P), m = {};
    for (const mode of ['without', 'with']) {
      const R = r.modes[mode];
      m[mode] = {
        missed: Math.round(R.risk[S.T]),
        cleared: S.hh(R.cleared), clearedMin: R.cleared,
        bjPeak: Math.round(R.bj.peak), bjPeakPct: Math.round(R.bj.peak / P.nodes.bj.cap * 100),
        maxWaitMin: Math.round(Math.max(...['bj', 'sp', 'hub', 'eh'].map(k => Math.max(...R[k].W)))),
        offsiteCarsPeak: Math.round(Math.max(...R.parks.offsite)),
        precinctPeak: Math.round(Math.max(...R.precinct))
      };
    }
    m.gateQueuePeak = Math.round(Math.max(...r.gateQ));
    return m;
  });
  process.stdout.write(JSON.stringify(out));
});
