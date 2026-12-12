// The cube contains monthly aggregate money in cents and sign-specific award sets.
function finance() {
  return { gross: 0, negative: 0, actions: 0, positiveActions: 0, negativeActions: 0, zeroActions: 0,
    awards: new Set(), recipients: new Set() };
}

function add(target, cell, direction) {
  const [, recipient, , positiveCount, negativeCount, zeroCount, gross, negative] = cell;
  const eligible = (sign) => direction === "all" || direction === sign;
  const counts = [
    eligible("positive") ? positiveCount : 0,
    eligible("negative") ? negativeCount : 0,
    eligible("zero") ? zeroCount : 0,
  ];
  const total = counts[0] + counts[1] + counts[2];
  if (total === 0) return;
  target.actions += total;
  target.positiveActions += counts[0];
  target.negativeActions += counts[1];
  target.zeroActions += counts[2];
  target.gross += eligible("positive") ? gross : 0;
  target.negative += eligible("negative") ? negative : 0;
  if (recipient) target.recipients.add(recipient);
  for (let sign = 0; sign < counts.length; sign += 1) {
    if (counts[sign]) cell[8 + sign].forEach((award) => target.awards.add(award));
  }
}

function summary(source) {
  const { awards, recipients, ...counts } = source;
  return { ...counts, net: source.gross - source.negative, awards: awards.size, recipients: recipients.size };
}

function bucket(buckets, key) {
  if (!buckets.has(key)) buckets.set(key, finance());
  return buckets.get(key);
}

export function ties(a, b) {
  return a < b ? -1 : Number(a > b);
}

export function alias(number, type = "R") {
  return number ? `${type}-${String(number).padStart(5, "0")}` : "Unidentified";
}

export function ratio(numerator, denominator) {
  return denominator ? numerator / denominator : null;
}

export function rankRecipients(byRecipient, gross) {
  const unidentified = byRecipient.get(0)?.gross ?? 0;
  const known = gross - unidentified;
  let cumulative = 0;
  const ranked = [...byRecipient]
    .filter(([id, value]) => id && value.gross > 0)
    .sort((a, b) => b[1].gross - a[1].gross || a[0] - b[0])
    .map(([id, value]) => {
      cumulative += value.gross;
      return { id, gross: value.gross, share: ratio(value.gross, gross), cumulative: ratio(cumulative, gross) };
    });
  return {
    ranked, unidentified,
    top5: ranked[Math.min(4, ranked.length - 1)]?.cumulative ?? (gross ? 0 : null),
    top10: ranked[Math.min(9, ranked.length - 1)]?.cumulative ?? (gross ? 0 : null),
    hhi: known ? 10_000 * ranked.reduce((sum, row) => sum + (row.gross / known) ** 2, 0) : null,
  };
}

function shortlisted(cells, eligible, direction) {
  const awards = new Map();
  for (const row of cells) {
    if (!eligible(row) || direction === "positive" || direction === "zero") continue;
    const [, , , award, positive, negative, zero, gross, deobligations, largest] = row;
    const record = awards.get(award) ?? { award, actions: 0, negativeActions: 0, gross: 0, negative: 0, largest: 0 };
    record.actions += direction === "negative" ? negative : positive + negative + zero;
    record.negativeActions += negative;
    record.gross += direction === "negative" ? 0 : gross;
    record.negative += deobligations;
    record.largest = Math.max(record.largest, largest);
    awards.set(award, record);
  }
  return [...awards.values()]
    .filter((row) => row.negativeActions)
    .sort((a, b) => b.negative - a.negative || a.award - b.award)
    .map((row) => ({ ...row, net: row.gross - row.negative }));
}

export function calculate(data, selection) {
  const { fy, from, through, recipient, psc, direction } = selection;
  const periods = data.months.filter(([month, year]) =>
    (fy === "all" || Number(fy) === year) && (!from || month >= from) && (!through || month <= through));
  const years = new Map(periods);
  const matches = ([month, entity, category]) => years.has(month)
    && (recipient === "all" || Number(recipient) === entity) && (psc === "all" || psc === category);
  const overall = finance();
  const byMonth = new Map(periods.map(([month]) => [month, finance()]));
  const byYear = new Map();
  const byRecipient = new Map();
  const byCategory = new Map();
  const byAdjustment = new Map();
  for (const cell of data.cells) {
    if (!matches(cell)) continue;
    const [month, entity, category] = cell;
    add(overall, cell, direction);
    add(byMonth.get(month), cell, direction);
    add(bucket(byYear, years.get(month)), cell, direction);
    add(bucket(byRecipient, entity), cell, direction);
    add(bucket(byCategory, category), cell, direction);
    if (cell[4] && (direction === "all" || direction === "negative")) {
      add(bucket(byAdjustment, `${entity}|${category}`), cell, direction);
    }
  }

  return {
    totals: summary(overall),
    months: [...byMonth].map(([month, value]) => ({ month, ...summary(value) })),
    years: [...byYear].map(([year, value]) => ({ year, ...summary(value) })).filter((row) => row.actions > 0),
    concentration: rankRecipients(byRecipient, overall.gross),
    categories: [...byCategory].map(([code, value]) => ({ code, ...summary(value) }))
      .filter((row) => row.actions > 0)
      .sort((a, b) => b.gross - a.gross || b.actions - a.actions || ties(a.code, b.code)),
    adjustments: [...byAdjustment].map(([key, value]) => {
      const [entity, code] = key.split("|");
      return { entity: Number(entity), code, ...summary(value) };
    }).sort((a, b) => b.negative - a.negative || a.entity - b.entity || ties(a.code, b.code)),
    shortlist: shortlisted(data.award_cells, matches, direction),
  };
}
