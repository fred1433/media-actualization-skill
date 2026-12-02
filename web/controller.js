/* Browser port of media-actualization/scripts/check_actualization.py.
 * Same inputs (the normalised bundle the Python script writes with --bundle-out),
 * same outputs, checked by tests/test_parity.py on every scenario the page offers.
 * No model, no network. */
(function (root) {
  'use strict';

  const SOURCE_CHANGED = 'Source updated after review. Recheck required.';
  const STATUS_LABELS = {
    blocked: 'Blocked',
    recheck_required: 'Recheck required',
    ready_for_finance_review: 'Ready for finance review',
  };
  const INJECTED_KINDS = new Set(['truncated_result', 'credit_without_period', 'double_fee', 'unassigned', 'source_changed']);
  const OVERAGE_CHOICES = {
    bill_with_approval: "Billed in full, with the client's written approval",
    absorb: 'Absorbed by the agency, not billed',
    cap: 'Billed at the cap; the excess is not billed this month',
  };

  // ------------------------------------------------------------ helpers
  function canon(v) {
    if (v === null || v === undefined) return 'null';
    if (Array.isArray(v)) return '[' + v.map(canon).join(',') + ']';
    if (typeof v === 'object') {
      const keys = Object.keys(v).sort(cmpStr);
      return '{' + keys.map(k => JSON.stringify(k) + ':' + canon(v[k])).join(',') + '}';
    }
    if (typeof v === 'number') {
      if (!Number.isInteger(v)) throw new Error('non-integer number in canonical data');
      return String(v);
    }
    return JSON.stringify(v);
  }
  function cmpStr(a, b) { return a < b ? -1 : a > b ? 1 : 0; }
  function cmp(a, b) {
    if (Array.isArray(a)) {
      for (let i = 0; i < Math.min(a.length, b.length); i++) {
        const c = cmp(a[i], b[i]);
        if (c) return c;
      }
      return a.length - b.length;
    }
    if (typeof a === 'number') return a - b;
    return cmpStr(a, b);
  }
  function sorted(arr) { return arr.slice().sort(cmp); }

  // SHA-256, synchronous, for fingerprints identical to Python's hashlib.
  const K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);
  function sha256hex(str) {
    const msg = new TextEncoder().encode(str);
    const l = msg.length;
    const withPad = ((l + 9 + 63) >> 6) << 6;
    const buf = new Uint8Array(withPad);
    buf.set(msg);
    buf[l] = 0x80;
    const bits = l * 8;
    const dv = new DataView(buf.buffer);
    dv.setUint32(withPad - 4, bits >>> 0);
    dv.setUint32(withPad - 8, Math.floor(bits / 0x100000000));
    const H = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
    const W = new Uint32Array(64);
    const rotr = (x, n) => (x >>> n) | (x << (32 - n));
    for (let off = 0; off < withPad; off += 64) {
      for (let i = 0; i < 16; i++) W[i] = dv.getUint32(off + i * 4);
      for (let i = 16; i < 64; i++) {
        const s0 = rotr(W[i - 15], 7) ^ rotr(W[i - 15], 18) ^ (W[i - 15] >>> 3);
        const s1 = rotr(W[i - 2], 17) ^ rotr(W[i - 2], 19) ^ (W[i - 2] >>> 10);
        W[i] = (W[i - 16] + s0 + W[i - 7] + s1) >>> 0;
      }
      let [a, b, c, d, e, f, g, h] = H;
      for (let i = 0; i < 64; i++) {
        const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        const ch = (e & f) ^ (~e & g);
        const t1 = (h + S1 + ch + K[i] + W[i]) >>> 0;
        const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        const mj = (a & b) ^ (a & c) ^ (b & c);
        const t2 = (S0 + mj) >>> 0;
        h = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      H[0] += a; H[1] += b; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
    }
    return Array.from(H, x => x.toString(16).padStart(8, '0')).join('');
  }
  const sha = obj => sha256hex(canon(obj));

  function fact(id, label, value, unit) { return { id, label, value, unit }; }
  const total = rs => rs.reduce((s, r) => s + r.cost_cents, 0);
  function rowsHash(rows) {
    return sha(sorted(rows.map(r => [r['Date'], r['Campaign ID'], r['Campaign Name'], r.cost_cents, r['Currency']])));
  }
  const key2 = (a, b) => a + '\u0000' + b;
  const minStr = arr => arr.reduce((m, x) => (m === null || x < m ? x : m), null);
  const maxStr = arr => arr.reduce((m, x) => (m === null || x > m ? x : m), null);
  const uniqSorted = arr => sorted(Array.from(new Set(arr)));

  // ------------------------------------------------------------ the check
  function check(bundle, decisionsIn) {
    const decisions = (decisionsIn === undefined || decisionsIn === null ? (bundle.decisions || []) : decisionsIn).slice();
    const period = bundle.period;
    const agreement = bundle.agreement;
    const currency = agreement.currency;
    const sources = new Map(bundle.sources.map(s => [s.id, s]));
    const exceptions = [];
    const notices = [];
    const used = decisions.map(() => false);

    const take = pred => {
      for (let i = 0; i < decisions.length; i++) {
        if (pred(decisions[i])) { used[i] = true; return decisions[i]; }
      }
      return null;
    };
    const add = (kind, key, title, line, facts, rule, missing, actions, blocking = true, status = 'open') => {
      const ex = { id: `${kind}:${key}`, kind, title, line, blocking, status, facts, rule, missing, actions,
        resolution: null, injected: INJECTED_KINDS.has(kind), detail: null };
      exceptions.push(ex);
      return ex;
    };
    const resolve = (ex, text) => { ex.status = 'resolved'; ex.resolution = text; };
    const inPeriod = d => period.start <= d && d <= period.end;

    const bySource = new Map();
    for (const r of bundle.rows) {
      if (!inPeriod(r['Date'])) continue;
      if (!bySource.has(r['Data Source id'])) bySource.set(r['Data Source id'], []);
      bySource.get(r['Data Source id']).push(r);
    }
    const rowsOf = sid => bySource.get(sid) || [];

    const summable = new Set();
    for (const [sid, s] of sources) {
      const srows = rowsOf(sid);
      if (s.expected && !srows.length) {
        add('incomplete_scope', sid, `${s.label}: no rows for the period`, null,
          [fact('source', 'Expected source', s.label, 'text'), fact('rows', 'Rows received', 0, 'count')],
          'Every expected source must be present before totals mean anything.',
          `A row-level pull of ${s.label} for the period.`, []);
        continue;
      }
      const bad = uniqSorted(srows.filter(r => r['Currency'] !== currency).map(r => r['Currency']));
      if (bad.length) {
        add('mixed_currency', sid, `${s.label}: amounts not in ${currency}`, null,
          [fact('currencies', 'Currencies found', bad.join(', '), 'text'),
            fact('rows', 'Rows affected', srows.filter(r => r['Currency'] !== currency).length, 'count')],
          'Clause 5.1: amounts are in USD and the agreement provides no conversion, so they are not added.',
          `The source re-pulled in ${currency}, or a signed conversion rule.`, []);
        continue;
      }
      // duplicates (two reports of one source, or a row pulled twice): the source is not summed
      const seen = new Map();
      let extra = 0;
      for (const r of srows) {
        const k = key2(r['Date'], r['Campaign ID']);
        seen.set(k, (seen.get(k) || 0) + 1);
        if (seen.get(k) > 1) extra += r.cost_cents;
      }
      const dups = sorted(Array.from(seen.entries()).filter(([, n]) => n > 1).map(([k]) => k.split('\u0000')));
      if (dups.length) {
        add('double_counted', sid, `${s.label}: the same campaign-day appears more than once`, null,
          [fact('keys', 'Campaign-days repeated', dups.length, 'count'),
            fact('first', 'First repeated day', dups[0][0], 'date'),
            fact('extra', 'Amount that would be counted twice', extra, 'cents')],
          'One campaign-day is one row. Duplicate campaign-day rows within an input source are blocked: ' +
            'the source is not summed until it is pulled again.',
          'Keep one report per source and pull again.', []);
        continue;
      }
      summable.add(sid);
    }
    for (const sid of bySource.keys()) {
      if (!sources.has(sid)) {
        add('incomplete_scope', sid, `Rows from an undeclared source: ${sid}`, null,
          [fact('source', 'Data Source id', sid, 'text'), fact('rows', 'Rows', rowsOf(sid).length, 'count')],
          'Only declared sources are summed.', 'Declare the source or remove its rows.', []);
      }
    }
    const summableSorted = sorted(Array.from(summable));

    // a pull whose row count equals a known default limit may be cut, draft or not
    const rowCap = bundle.row_cap_default === undefined ? 500 : bundle.row_cap_default;
    let allIn = 0;
    for (const v of bySource.values()) allIn += v.length;
    const scopes = [['all', 'All sources', allIn]];
    for (const [sid, s] of sources) scopes.push([sid, s.label, rowsOf(sid).length]);
    for (const [key, label, n] of scopes) {
      if (rowCap && n === rowCap && !(key !== 'all' && sources.size === 1)) {
        const conf = take(d => d.action === 'confirm_row_count' && d.scope === key && d.rows === n);
        const ex = add('possibly_truncated', key, 'Possibly truncated: the pull has exactly the default row limit', null,
          [fact('scope', 'Scope', label, 'text'), fact('rows', 'Rows received', n, 'count'),
            fact('cap', 'Default row limit', rowCap, 'count')],
          "A row count equal to a tool's default limit may mean the table was cut. " +
            'A person confirms the count in the source before the totals are used.',
          "The period's row count, read in the source itself.",
          [{ action: 'confirm_row_count', label: 'Confirm the row count in the source', params: { scope: key, rows: n } }]);
        if (conf) resolve(ex, 'Row count confirmed in the source by a recorded decision.');
      }
    }

    const lineIds = new Set(agreement.lines.map(l => l.line));
    const lineLabel = new Map(agreement.lines.map(l => [l.line, l.label]));
    const baseMap = new Map();
    for (const m of bundle.mapping) {
      if (m['Client'] === bundle.client.id && lineIds.has(m['IO line'])) baseMap.set(key2(m['Data Source id'], m['Campaign ID']), m['IO line']);
    }
    const mapping = new Map(baseMap);
    const decided = new Map();
    decisions.forEach((d, i) => {
      const k = key2(d.source_id, d.campaign_id);
      if (d.action === 'map_campaign' && lineIds.has(d.line) && !baseMap.has(k) && !decided.has(k)) {
        if (rowsOf(d.source_id).some(r => r['Campaign ID'] === d.campaign_id)) {
          decided.set(k, d.line);
          mapping.set(k, d.line);
          used[i] = true;
        }
      }
    });

    const lineRows = new Map(agreement.lines.map(l => [l.line, []]));
    const unassigned = [];
    for (const sid of summableSorted) {
      for (const r of rowsOf(sid)) {
        const ln = mapping.get(key2(sid, r['Campaign ID']));
        (lineRows.has(ln) ? lineRows.get(ln) : unassigned).push(r);
      }
    }

    const unknownSet = new Map();
    for (const sid of summableSorted) {
      for (const r of rowsOf(sid)) {
        if (!baseMap.has(key2(sid, r['Campaign ID']))) unknownSet.set(key2(r['Data Source id'], r['Campaign ID']), [r['Data Source id'], r['Campaign ID']]);
      }
    }
    for (const [sid, cid] of sorted(Array.from(unknownSet.values()))) {
      const crow = rowsOf(sid).filter(r => r['Campaign ID'] === cid);
      const ex = add('unassigned', cid, 'Campaign not in the mapping table', 'unassigned',
        [fact('campaign_id', 'Campaign ID', cid, 'text'),
          fact('campaign_name', 'Name in the source', uniqSorted(crow.map(r => r['Campaign Name']))[0], 'text'),
          fact('source', 'Source', sources.get(sid).label, 'text'), fact('rows', 'Rows', crow.length, 'count'),
          fact('first_day', 'First day', minStr(crow.map(r => r['Date'])), 'date'),
          fact('amount', 'Amount, kept in the totals', total(crow), 'cents')],
        'Clients are assigned by campaign ID, never by name. An unknown ID stays in the totals under Unassigned.',
        'Which client and IO line this campaign ID belongs to.',
        [{ action: 'map_campaign', label: `Map this campaign ID to the ${sources.get(sid).label} line`,
          params: { source_id: sid, campaign_id: cid, line: sources.get(sid).line } }]);
      if (decided.has(key2(sid, cid))) {
        resolve(ex, `Mapped to the ${lineLabel.get(decided.get(key2(sid, cid)))} line by a recorded decision. Its rows moved with it.`);
      }
    }

    const lines = [];
    for (const al of agreement.lines) {
      const sid = al.source_id;
      const ok = summable.has(sid);
      const rs = lineRows.get(al.line);
      const delivered = ok ? total(rs) : null;
      lines.push({
        id: al.line, label: al.label, kind: 'media', cap_cents: al.cap_cents,
        delivered_cents: delivered, remaining_cents: ok ? al.cap_cents - delivered : null,
        billable: ok, amount_cents: delivered, draft_cents: null,
        provenance: { kind: 'rows', source_id: sid, campaign_ids: uniqSorted(rs.map(r => r['Campaign ID'])), row_count: rs.length },
        flags: [],
      });
    }
    const lineById = new Map(lines.map(l => [l.id, l]));

    const draft = bundle.draft;
    const draftDiscarded = draft ? Boolean(take(d => d.action === 'use_row_level')) : false;
    if (draft) {
      const media = draft.lines.filter(dl => dl.kind === 'media' && lineById.has(dl.line));
      const cap = draft.row_limit || (bundle.row_cap_default === undefined ? 500 : bundle.row_cap_default);
      if (!draftDiscarded) for (const dl of media) lineById.get(dl.line).draft_cents = dl.amount_cents;
      // one scope for the whole comparison: every summed row and the draft's row keys, of the same
      // version, whatever the client mapping says, so a mapping decision cannot move this amount
      const keys = new Set(draft.row_keys || []);
      const allRows = [];
      for (const sid of summableSorted) allRows.push(...rowsOf(sid));
      const missing = allRows.filter(r => !keys.has(`${r['Date']}|${r['Data Source id']}|${r['Campaign ID']}`));
      if ((draft.rows_returned || 0) === cap && missing.length) {
        const full = total(allRows);
        const gap = total(missing);
        const unmapped = missing.filter(r => !baseMap.has(key2(r['Data Source id'], r['Campaign ID'])));
        const byDay = new Map();
        for (const r of missing) {
          if (!byDay.has(r['Date'])) byDay.set(r['Date'], [0, 0]);
          const x = byDay.get(r['Date']); x[0] += 1; x[1] += r.cost_cents;
        }
        const ex = add('truncated_result', 'draft', 'The draft was summed from a capped result', null,
          [fact('draft_rows', 'Rows the draft summed', draft.rows_returned, 'count'),
            fact('cap', 'Default row limit of the tool it used', cap, 'count'),
            fact('tool', 'Tool', draft.tool || 'unknown', 'text'),
            fact('replay_rows', 'Rows in the row-level pull', allRows.length, 'count'),
            fact('missing_rows', 'Rows the draft never saw', missing.length, 'count'),
            fact('missing_from', 'Missing rows start', minStr(missing.map(r => r['Date'])), 'date'),
            fact('missing_to', 'Missing rows end', maxStr(missing.map(r => r['Date'])), 'date'),
            fact('received_total', 'Rows the draft saw, summed', full - gap, 'cents'),
            fact('full_total', 'All rows, summed', full, 'cents'),
            fact('gap', 'Rows the draft never saw, summed', gap, 'cents'),
            fact('missing_unmapped_rows', 'Of these, rows of a campaign not in the mapping table', unmapped.length, 'count'),
            fact('missing_unmapped', 'Of these, amount of a campaign not in the mapping table', total(unmapped), 'cents')],
          "A row count equal to the tool's default limit means the table may be cut. Totals come from row-level data only.",
          'A person to retire the draft totals. The row-level replay is already complete.',
          [{ action: 'use_row_level', label: 'Retire the draft totals', params: {} }]);
        ex.detail = { by_day: sorted(Array.from(byDay.keys())).map(d => ({ date: d, rows: byDay.get(d)[0], cents: byDay.get(d)[1] })) };
        if (draftDiscarded) resolve(ex, 'Draft totals retired by a recorded decision. Every media line now comes from the row-level replay.');
        for (const dl of media) lineById.get(dl.line).flags.push(ex.id);
      } else {
        for (const dl of media) {
          const ln = lineById.get(dl.line);
          if (ln.amount_cents !== null && dl.amount_cents !== ln.amount_cents) {
            const ex = add('draft_mismatch', dl.line, `${dl.label}: draft differs from the replay`, dl.line,
              [fact('draft', 'Draft', dl.amount_cents, 'cents'),
                fact('replay', 'Replayed from rows', ln.amount_cents, 'cents'),
                fact('diff', 'Difference', ln.amount_cents - dl.amount_cents, 'cents')],
              'The billed amount is the replayed amount. A draft that differs is retired, not averaged.',
              'Retire the draft figure.',
              [{ action: 'use_row_level', label: 'Rebuild from row-level data', params: {} }]);
            if (draftDiscarded) resolve(ex, 'Draft figure retired by a recorded decision.');
            ln.flags.push(ex.id);
          }
        }
      }
    }

    // invoices attach by billable activity dates, never by issue date
    const attachedInvoices = (bundle.invoice || []).filter(inv =>
      inPeriod(inv['Billable Activity Start Date']) && inPeriod(inv['Billable Activity End Date']));
    const gadsLine = lineById.get('gads');
    const gadsKnown = gadsLine !== undefined && gadsLine.amount_cents !== null;
    const gadsCampaigns = new Set();
    for (const [k, ln] of mapping) if (ln === 'gads') gadsCampaigns.add(k.split('\u0000')[1]);
    const memo = [];
    // this version reconciles one Google Ads invoice line per month; more is refused, never picked silently
    const inv = attachedInvoices.length === 1 ? attachedInvoices[0] : null;
    if (attachedInvoices.length > 1) {
      add('invoice_scope', 'gads', 'More than one Google Ads invoice line for the month', 'gads',
        [fact('invoices', 'Invoice lines for the period', attachedInvoices.length, 'count'),
          fact('invoice_ids', 'Invoice IDs', uniqSorted(attachedInvoices.map(i => i['Invoice ID'])).join(', '), 'text'),
          fact('invoiced', 'Total of those lines', attachedInvoices.reduce((s, i) => s + i.total_cents, 0), 'cents')],
        'This version reconciles one Google Ads invoice line per month. Several lines (account budgets or ' +
          'invoices) are refused, not summed or picked silently.',
        'The extra invoice lines reconciled by hand, or a controller that handles them.', []);
    }
    const creditLinesDraft = (draft ? draft.lines : []).filter(dl => dl.kind === 'credit');
    for (const dl of creditLinesDraft) {
      const docDec = take(d => d.action === 'attach_document' && d.document === 'gads-bill-details');
      const doc = docDec ? bundle.documents['gads-bill-details'] : null;
      const docLines = (doc && doc.lines) || [];
      const docSum = docLines.reduce((s, x) => s + x.amount_cents, 0);
      const months = uniqSorted(docLines.map(x => x['Original month of service']));
      const facts = [fact('draft_credit', 'Credit netted in the draft', dl.amount_cents, 'cents')];
      if (inv && gadsKnown) {
        facts.push(fact('invoice_id', 'Invoice', inv['Invoice ID'], 'text'),
          fact('issued', 'Issued', inv['Invoice Issue Date'], 'date'),
          fact('activity', 'Billable activity', `${inv['Billable Activity Start Date']}/${inv['Billable Activity End Date']}`, 'text'),
          fact('invoice_total', 'Invoice total', inv.total_cents, 'cents'),
          fact('delivered', 'Delivered in the period, from rows', gadsLine.amount_cents, 'cents'),
          fact('gap', 'Invoice minus delivery', inv.total_cents - inv.regulatory_cents - gadsLine.amount_cents, 'cents'));
      }
      facts.push(fact('service_month', 'Original month of service', docDec && docLines.length ? months.join(', ') : 'missing', 'text'));
      const ex = add('credit_without_period', dl.line, 'A credit was netted without its month of service', dl.line, facts,
        "Clause 3.4: a credit belongs to its month of service and is never offset against another month's delivery.",
        'The bill details line for this credit, with its original month of service.',
        [{ action: 'attach_document', label: 'Attach the bill details', params: { document: 'gads-bill-details' } }]);
      const docInvoices = uniqSorted(docLines.map(x => x['Invoice ID']));
      const docCampaigns = uniqSorted(docLines.map(x => x['Campaign ID']));
      const sameInvoice = Boolean(inv) && docInvoices.length === 1 && docInvoices[0] === inv['Invoice ID'];
      const sameScope = docCampaigns.length > 0 && docCampaigns.every(c => gadsCampaigns.has(c));
      let moved = false;
      if (docDec && docLines.length && docSum === dl.amount_cents && sameInvoice && sameScope) {
        const month = months.length === 1 ? months[0] : null;
        if (month && period.start.slice(0, 7) !== month) {
          resolve(ex, `Bill details show the credit is for ${month}. Removed from this month and listed for ${month}.`);
          memo.push({ id: dl.line, label: `Credit for ${month} service, passed back separately`, amount_cents: dl.amount_cents,
            service_month: month, provenance: { kind: 'document', document: 'gads-bill-details', invoice: docLines[0]['Invoice ID'] } });
          moved = true;
        } else if (month) {
          resolve(ex, "Bill details show the credit is for this month. It stays on this month's sheet.");
        } else {
          ex.facts.push(fact('doc_months', 'Months in the bill details', months.join(', '), 'text'));
        }
      } else if (docDec && docLines.length && docSum === dl.amount_cents) {
        ex.facts.push(fact('doc_invoice', 'Invoice on the bill details', docInvoices.join(', '), 'text'));
        ex.facts.push(fact('doc_campaign', 'Campaign on the bill details', docCampaigns.join(', '), 'text'));
        ex.missing = 'Bill details from the invoice attached to this month' + (inv ? ` (${inv['Invoice ID']})` : '') +
          ", for a campaign on this client's Google Ads line.";
      } else if (docDec) {
        ex.facts.push(fact('doc_sum', 'Bill details total', docSum, 'cents'));
        ex.missing = 'Bill details that match the netted credit to the cent.';
      }
      if (moved) continue;
      lines.push({ id: dl.line, label: dl.label, kind: 'credit', cap_cents: null, delivered_cents: null, remaining_cents: null,
        billable: true, amount_cents: dl.amount_cents, draft_cents: null,
        provenance: { kind: 'draft_line', line: dl.line }, flags: [ex.id] });
    }

    // the invoice residual, always: invoice minus regulatory costs, delivery and the credits on file
    if (gadsKnown && inv) {
      const credits = creditLinesDraft.reduce((s, dl) => s + dl.amount_cents, 0);
      const gap = inv.total_cents - inv.regulatory_cents - gadsLine.amount_cents - credits;
      if (gap !== 0) {
        add('invoice_gap', 'gads', 'Invoice and delivery differ, with nothing to explain it', 'gads',
          [fact('invoice_total', 'Invoice total', inv.total_cents, 'cents'),
            fact('delivered', 'Delivered in the period, from rows', gadsLine.amount_cents, 'cents'),
            fact('credits', 'Credits listed against this invoice', credits, 'cents'),
            fact('gap', 'Gap', gap, 'cents')],
          'An invoice gap stays open until a document explains it, credit or not.',
          'The bill details for the gap.', []);
      }
    }

    for (const dl of (draft ? draft.lines : [])) {
      if (dl.kind !== 'data_fee') continue;
      const included = ((agreement.cost_metric_includes || {})[dl.source_id] || []).includes('licensed data');
      const removed = take(d => d.action === 'remove_line' && d.line === dl.line);
      let flags;
      if (included) {
        const ex = add('double_fee', dl.line, 'A data charge already inside the DSP total', dl.line,
          [fact('line', 'Draft line', dl.label, 'text'),
            fact('amount', 'Amount added on top', dl.amount_cents, 'cents'),
            fact('metric', 'Cost metric billed', 'Advertiser Total Cost', 'text'),
            fact('clause', 'Agreement clause', '3.2', 'text')],
          "Clause 3.2, read with TTD's advertising terms 1.6 and 1.10: Total Cost is Media Spend plus Fees, and Media Spend includes licensed data.",
          'Either a clause that allows a separate data charge, or the line removed.',
          [{ action: 'remove_line', label: 'Remove the separate data line', params: { line: dl.line } }]);
        if (removed) {
          resolve(ex, 'Separate data line removed by a recorded decision. Licensed data stays inside the DSP total.');
          continue;
        }
        flags = [ex.id];
      } else {
        if (removed) continue;
        flags = [];
      }
      lines.push({ id: dl.line, label: dl.label, kind: 'data_fee', cap_cents: null, delivered_cents: null, remaining_cents: null,
        billable: true, amount_cents: dl.amount_cents, draft_cents: null,
        provenance: { kind: 'draft_line', line: dl.line }, flags });
    }

    for (const al of agreement.lines) {
      const ln = lineById.get(al.line);
      if (ln.delivered_cents !== null && ln.delivered_cents > al.cap_cents) {
        const over = ln.delivered_cents - al.cap_cents;
        const defined = d => d.action === 'decide_overage' && d.line === al.line &&
          Object.prototype.hasOwnProperty.call(OVERAGE_CHOICES, d.choice) && d.amount_cents === over &&
          (d.choice !== 'bill_with_approval' || String(d.approval_ref || '').trim() !== '');
        const dec = take(defined);
        const ex = add('io_overage', al.line, `${al.label}: delivery above the IO cap`, al.line,
          [fact('cap', 'IO cap', al.cap_cents, 'cents'), fact('delivered', 'Delivered', ln.delivered_cents, 'cents'),
            fact('over', 'Above the cap', over, 'cents')],
          "Clause 2.1: spend above a cap is billed only with the client's written approval. Until an outcome " +
            'is recorded with its amount, the code neither bills nor trims it, and the sheet stays blocked.',
          'An outcome recorded by the account lead, with the amount: billed with a written approval ' +
            'reference, absorbed by the agency, or billed at the cap. Asking for approval is not an outcome.',
          Object.keys(OVERAGE_CHOICES).map(c => ({ action: 'decide_overage', label: OVERAGE_CHOICES[c],
            params: Object.assign({ line: al.line, choice: c, amount_cents: over }, c === 'bill_with_approval' ? { approval_ref: '' } : {}) })),
          true, 'decision_required');
        if (dec) {
          const c = dec.choice;
          if (c === 'bill_with_approval') {
            resolve(ex, `${OVERAGE_CHOICES[c]} (${String(dec.approval_ref).trim()}).`);
          } else {
            ln.amount_cents = al.cap_cents;
            resolve(ex, `${OVERAGE_CHOICES[c]}. The line is billed at its cap.`);
            memo.push({ id: ex.id, label: `${al.label}, above the IO cap: ${OVERAGE_CHOICES[c][0].toLowerCase() + OVERAGE_CHOICES[c].slice(1)}`,
              amount_cents: over, service_month: null, provenance: { kind: 'decision', exception: ex.id, choice: c } });
          }
        }
        ln.flags.push(ex.id);
      }
    }

    const review = bundle.review;
    const currentHashes = {};
    for (const sid of sources.keys()) currentHashes[sid] = rowsHash(rowsOf(sid));
    if (review) {
      const revSources = review.sources || {};
      for (const sid of sorted(Object.keys(revSources))) {
        const h = revSources[sid];
        if (sid in currentHashes && currentHashes[sid] !== h) {
          const rec = take(d => d.action === 'recheck_source' && d.source_id === sid && d.rows_hash === currentHashes[sid]);
          const s = sources.get(sid);
          const ex = add('source_changed', sid, SOURCE_CHANGED, s.line,
            [fact('source', 'Source', s.label, 'text'),
              fact('reviewed_at', 'Reviewed', review.reviewed_at || '', 'date'),
              fact('pulled_at', 'Pulled again', s.pulled_at || '', 'date'),
              fact('changed_rows', 'Rows that changed', changedRows(review, sid, rowsOf(sid)), 'count'),
              fact('change', 'Change in the source total', changeAmount(review, sid, rowsOf(sid)), 'cents')],
            'A figure reviewed on one version of the data is not valid for another.',
            'A person compares the re-pulled rows and accepts them.',
            [{ action: 'recheck_source', label: 'Recheck and accept the re-pulled rows', params: { source_id: sid, rows_hash: currentHashes[sid] } }]);
          ex.detail = { rows: changedDetail(review, sid, rowsOf(sid)) };
          if (rec) resolve(ex, 'Re-pulled rows compared and accepted by a recorded decision.');
          const ln = lineById.get(s.line);
          if (ln) ln.flags.push(ex.id);
        }
      }
    }

    if (unassigned.length) {
      lines.push({ id: 'unassigned', label: 'Unassigned', kind: 'unassigned', cap_cents: null,
        delivered_cents: total(unassigned), remaining_cents: null, billable: false,
        amount_cents: total(unassigned), draft_cents: null,
        provenance: { kind: 'rows', source_id: null, campaign_ids: uniqSorted(unassigned.map(r => r['Campaign ID'])), row_count: unassigned.length },
        flags: exceptions.filter(e => e.kind === 'unassigned' && e.status !== 'resolved').map(e => e.id) });
    }

    const zones = Array.from(sources.values()).map(s => [s.label, s.timezone || 'unknown']);
    const zonesU = [];
    const seenZ = new Set();
    for (const z of zones) { const k = key2(z[0], z[1]); if (!seenZ.has(k)) { seenZ.add(k); zonesU.push(z); } }
    zonesU.sort((a, b) => cmp(a, b));
    zonesU.sort((a, b) => cmpStr(a[0], b[0]));
    if (new Set(zonesU.map(z => z[1])).size > 1) {
      notices.push({ id: 'mixed_timezones', title: 'Sources end the month in different time zones',
        facts: zonesU.map(([label, z], i) => fact(`tz_${i}`, label, z, 'text')),
        text: 'Each source is dated in its own time zone and nothing is redistributed between days. ' +
          'If one cutoff is needed, ask for a The Trade Desk connection set to the billing time zone: ' +
          "an existing connection's report time zone cannot be changed." });
    }

    const allSummableRows = [];
    for (const sid of summableSorted) allSummableRows.push(...rowsOf(sid));
    const deliveredTotal = total(allSummableRows);
    const linesDelivered = lines.filter(l => l.kind === 'media' || l.kind === 'unassigned').reduce((s, l) => s + (l.delivered_cents || 0), 0);
    if (linesDelivered !== deliveredTotal) throw new Error('footing broken: lines do not add up to the rows');
    const billable = lines.filter(l => l.billable && l.amount_cents !== null).reduce((s, l) => s + l.amount_cents, 0);
    const feeRate = agreement.fee.rate_basis_points;
    const fee = billable >= 0 ? Math.floor((billable * feeRate + 5000) / 10000) : -Math.floor((-billable * feeRate + 5000) / 10000);
    const openEx = exceptions.filter(e => e.status !== 'resolved' && e.blocking);
    let status;
    if (openEx.some(e => e.kind === 'source_changed')) status = 'recheck_required';
    else if (openEx.length) status = 'blocked';
    else status = 'ready_for_finance_review';
    const footing = { rows_replayed: allSummableRows.length, delivered_total_cents: deliveredTotal,
      billable_media_cents: billable, fee_rate_basis_points: feeRate, fee_cents: fee, total_to_bill_cents: billable + fee };

    for (const ex of exceptions) {
      ex.fingerprint = sha({ kind: ex.kind, line: ex.line, facts: ex.facts.map(f => [f.id, f.value]) }).slice(0, 16);
    }
    const closeFp = sha({ status, exceptions: sorted(exceptions.map(e => [e.id, e.status])), footing }).slice(0, 16);

    const attachedDocs = new Set(decisions.filter(d => d.action === 'attach_document').map(d => d.document));
    const docs = sorted(Object.keys(bundle.documents)).map(did => {
      const d = bundle.documents[did];
      let st = d.status;
      if (attachedDocs.has(did) && st === 'on_request') st = 'attached';
      return { id: did, label: d.label, status: st };
    });

    return {
      period, client: bundle.client,
      agreement: { id: agreement.id, title: agreement.title, signed: agreement.signed || false },
      status, status_label: STATUS_LABELS[status], lines, memo, footing, exceptions, notices,
      sources: Array.from(sources.entries()).map(([sid, s]) => ({ id: sid, label: s.label, timezone: s.timezone, pulled_at: s.pulled_at,
        rows: rowsOf(sid).length, rows_hash: currentHashes[sid] })),
      documents: docs,
      unused_decisions: decisions.filter((d, i) => !used[i]),
      fingerprint: closeFp,
    };
  }

  function changedRows(review, sid, rows) {
    const before = new Map(((review.rows || {})[sid] || []).map(r => [key2(r[0], r[1]), r[2]]));
    const now = new Map(rows.map(r => [key2(r['Date'], r['Campaign ID']), r.cost_cents]));
    const keys = new Set([...before.keys(), ...now.keys()]);
    let n = 0;
    for (const k of keys) if (before.get(k) !== now.get(k)) n++;
    return n;
  }
  function changedDetail(review, sid, rows) {
    const before = new Map(((review.rows || {})[sid] || []).map(r => [key2(r[0], r[1]), r[2]]));
    const now = new Map(rows.map(r => [key2(r['Date'], r['Campaign ID']), r.cost_cents]));
    const names = new Map(rows.map(r => [key2(r['Date'], r['Campaign ID']), r['Campaign Name']]));
    const keys = sorted(Array.from(new Set([...before.keys(), ...now.keys()])).map(k => k.split('\u0000')));
    const out = [];
    for (const [d, c] of keys) {
      const k = key2(d, c);
      const b = before.has(k) ? before.get(k) : null;
      const a = now.has(k) ? now.get(k) : null;
      if (b !== a) out.push({ date: d, campaign_id: c, campaign_name: names.get(k) || '', before_cents: b, after_cents: a, diff_cents: (a || 0) - (b || 0) });
    }
    return out;
  }
  function changeAmount(review, sid, rows) {
    const before = ((review.rows || {})[sid] || []).reduce((s, r) => s + r[2], 0);
    return total(rows) - before;
  }

  // ------------------------------------------------------------ Claude notes
  const NUMBER_WORDS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven',
    'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen',
    'twenty', 'thirty', 'forty', 'fifty', 'hundred', 'thousand', 'million', 'percent', 'half', 'dozen',
    'first', 'second', 'third', 'fourth', 'fifth', 'single', 'double', 'twice', 'once'];
  const MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october',
    'november', 'december', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];
  const PLATFORM_NAMES = ['meta', 'facebook', 'instagram', 'google', 'youtube', 'trade desk', 'ttd', 'bombora', 'funnel',
    'linkedin', 'tiktok', 'reddit', 'microsoft', 'bing', 'dv360'];

  // Common words a client's name may carry; banning them would hide every note.
  const COMMON_WORDS = new Set(['the', 'and', 'for', 'with', 'media', 'data', 'group', 'agency', 'company', 'inc', 'llc', 'ltd',
    'corp', 'corporation', 'partners', 'digital', 'marketing', 'global', 'international', 'holdings',
    'solutions', 'services', 'studio', 'studios', 'fictional']);
  function forbiddenTerms(bundle) {
    const terms = new Set([...NUMBER_WORDS, ...MONTHS, ...PLATFORM_NAMES]);
    for (const w of bundle.client.name.match(/[A-Za-z]{3,}/g) || []) if (!COMMON_WORDS.has(w.toLowerCase())) terms.add(w.toLowerCase());
    for (const r of bundle.rows) { terms.add(r['Campaign Name'].toLowerCase()); terms.add(r['Campaign ID'].toLowerCase()); }
    for (const s of bundle.sources) terms.add(s.label.toLowerCase());
    return sorted(Array.from(terms));
  }
  const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  function noteProblems(text, terms) {
    const problems = [];
    text = text || '';
    if (/\d/.test(text)) problems.push('contains a digit');
    if (/[$%€£]/.test(text)) problems.push('contains a currency or percent sign');
    const low = text.toLowerCase();
    for (const t of terms) {
      if (new RegExp('(?<![a-z0-9])' + escRe(t) + '(?![a-z0-9])').test(low)) problems.push(`names '${t}'`);
    }
    return problems;
  }
  function validateNotes(bundle, result) {
    const notes = bundle.notes || {};
    const terms = forbiddenTerms(bundle);
    const byId = new Map(result.exceptions.map(e => [e.id, e]));
    const shown = {};
    const rejected = [];
    for (const n of notes.exception_notes || []) {
      const ex = byId.get(n.exception_id);
      const reasons = [];
      if (!ex) reasons.push('no such exception in this result');
      else {
        if (n.fingerprint !== ex.fingerprint) reasons.push('written for other data');
        if (ex.status === 'resolved') reasons.push('exception already resolved');
        const factIds = new Set(ex.facts.map(f => f.id));
        const cites = n.cites || [];
        if (!cites.length || cites.some(c => !factIds.has(c))) reasons.push("cites facts that are not this exception's");
      }
      for (const field of ['hypothesis', 'question']) for (const p of noteProblems(n[field] || '', terms)) reasons.push(`${field} ${p}`);
      if (reasons.length) rejected.push({ exception_id: n.exception_id, reasons });
      else if (!(n.exception_id in shown)) shown[n.exception_id] = n;
    }
    let close = null;
    for (const c of notes.close_notes || []) {
      if (c.fingerprint === result.fingerprint && !noteProblems(c.text || '', terms).length) { close = c; break; }
    }
    return { exception_notes: shown, close_note: close, rejected };
  }

  const api = { check, validateNotes, noteProblems, forbiddenTerms, sha256hex, canon, rowsHash, SOURCE_CHANGED };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Actualization = api;
})(typeof window !== 'undefined' ? window : globalThis);
