const colors = { ink: "#243e52", teal: "#16665d", copper: "#aa5236", muted: "#4c6068", grid: "#d9e1dc" };
const millions = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const decimal = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const count = (value) => new Intl.NumberFormat("en-US").format(value);
export const money = (cents) => `${cents < 0 ? "−" : ""}$${decimal.format(Math.abs(cents) / 100)}`;
export const compactMoney = (cents) => {
  const dollars = Math.abs(cents) / 100;
  const sign = cents < 0 ? "−" : "";
  if (dollars >= 1e9) return `${sign}$${millions.format(dollars / 1e9)}B`;
  if (dollars >= 1e6) return `${sign}$${millions.format(dollars / 1e6)}M`;
  if (dollars >= 1e3) return `${sign}$${millions.format(dollars / 1e3)}K`;
  return money(cents);
};
export const share = (value, digits = 1) => value === null ? "—" : `${(value * 100).toFixed(digits)}%`;

function canvasFor(canvas) {
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return null;
  const scale = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  ctx.font = "11px 'Segoe UI', system-ui, sans-serif";
  ctx.lineWidth = 1;
  return { ctx, width, height };
}

function line(ctx, points, color, weight = 1, dash = []) {
  if (!points.length) return;
  ctx.beginPath();
  ctx.strokeStyle = color;
  ctx.lineWidth = weight;
  ctx.setLineDash(dash);
  ctx.moveTo(...points[0]);
  for (const point of points.slice(1)) ctx.lineTo(...point);
  ctx.stroke();
  ctx.setLineDash([]);
}

function text(ctx, message, x, y, options = {}) {
  ctx.save();
  ctx.fillStyle = options.color ?? colors.muted;
  ctx.textAlign = options.align ?? "left";
  if (options.weight) ctx.font = `${options.weight} 11px 'Segoe UI', system-ui, sans-serif`;
  ctx.fillText(message, x, y);
  ctx.restore();
}

function note(canvas, message) {
  const { ctx, width, height } = canvas;
  text(ctx, message, width / 2, height / 2, { align: "center" });
}

function stepSize(maximum, count) {
  const raw = maximum / count;
  const unit = 10 ** Math.floor(Math.log10(raw || 1));
  return [1, 2, 2.5, 5, 10].find((step) => step * unit >= raw) * unit;
}

function axis({ ctx, width, height }, minimum, maximum, options = {}) {
  const left = options.left ?? 63;
  const right = width - (options.right ?? 18);
  const bottom = height - 31;
  const top = 18;
  const step = Math.max(1, stepSize(maximum - minimum, 5));
  const low = options.percent ? 0 : Math.floor(minimum / step) * step;
  const high = options.percent ? 1 : Math.max(step, Math.ceil(maximum / step) * step);
  const y = (value) => bottom - (value - low) * (bottom - top) / (high - low);
  const ticks = options.percent ? [0, .25, .5, .75, 1] :
    Array.from({ length: Math.round((high - low) / step) + 1 }, (_, index) => low + index * step);
  for (const tick of ticks) {
    line(ctx, [[left, y(tick)], [right, y(tick)]], tick === 0 ? "#aebeb7" : colors.grid);
    text(ctx, options.percent ? share(tick, 0) : compactMoney(tick), left - 7, y(tick) + 4, { align: "right" });
  }
  return { left, right, bottom, top, y };
}

function dot(ctx, x, y, fill) {
  ctx.beginPath();
  ctx.arc(x, y, 2.7, 0, Math.PI * 2);
  ctx.fillStyle = fill;
  ctx.fill();
}

export function trend(element, months) {
  const canvas = canvasFor(element);
  if (!canvas) return;
  if (!months.some((row) => row.actions)) return note(canvas, "No actions in the selected months.");
  const { ctx, width } = canvas;
  const maximum = Math.max(1, ...months.map((row) => row.gross));
  const minimum = Math.min(0, ...months.map((row) => -row.negative));
  const { left, right, bottom, y } = axis(canvas, minimum, maximum);
  const x = (index) => months.length === 1 ? (left + right) / 2 : left + index * (right - left) / (months.length - 1);
  const series = [
    [colors.teal, (row) => row.gross, []],
    [colors.ink, (row) => row.net, [5, 2]],
    [colors.copper, (row) => -row.negative, []],
  ];
  for (const [color, value, dash] of series) {
    const points = months.map((row, index) => [x(index), y(value(row))]);
    line(ctx, points, color, 2, dash);
    if (months.length <= 8) points.forEach(([px, py]) => dot(ctx, px, py, color));
  }
  const stride = Math.ceil(months.length / Math.max(2, Math.floor((width - 100) / 77)));
  months.forEach((row, index) => {
    if (index % stride === 0 || (index === months.length - 1 && (index % stride) * (right - left) >= 68 * (months.length - 1))) {
      const month = new Date(`${row.month}-01T00:00:00Z`);
      const label = new Intl.DateTimeFormat("en", { month: "short", year: "2-digit", timeZone: "UTC" }).format(month);
      text(ctx, label, x(index), bottom + 19, { align: "center" });
    }
  });
}

export function bridge(element, selected) {
  const canvas = canvasFor(element);
  if (!canvas) return;
  if (!selected.actions) return note(canvas, "No selected obligations.");
  const { ctx, width } = canvas;
  const { left, right, bottom, y } = axis(canvas, Math.min(0, selected.net), Math.max(1, selected.gross),
    { left: 60, right: 8 });
  const levels = [
    { from: 0, to: selected.gross, label: "Gross", color: colors.teal, change: selected.gross },
    { from: selected.gross, to: selected.net, label: "Deobligations", color: colors.copper, change: -selected.negative },
    { from: 0, to: selected.net, label: "Net", color: colors.ink, change: selected.net },
  ];
  const band = (right - left) / levels.length;
  const size = Math.min(67, band * .52);
  levels.forEach(({ from, to, label, color, change }, index) => {
    const center = left + (index + .5) * band;
    const ceiling = Math.min(y(from), y(to));
    ctx.fillStyle = color;
    ctx.fillRect(center - size / 2, ceiling, size, Math.max(1, Math.abs(y(to) - y(from))));
    if (index < 2) {
      line(ctx, [[center + size / 2, y(to)], [center + band - size / 2, y(to)]], colors.muted, 1, [3, 3]);
    }
    text(ctx, label, center, bottom + 20, { align: "center" });
    if (width > 300) text(ctx, compactMoney(change), center, Math.max(12, ceiling - 6), { align: "center", color, weight: 600 });
  });
}

export function pareto(element, ranked) {
  const canvas = canvasFor(element);
  if (!canvas) return;
  if (!ranked.length) return note(canvas, "No identified recipients with positive obligations.");
  const { ctx } = canvas;
  const { left, right, bottom, y } = axis(canvas, 0, 1, { percent: true, left: 44 });
  // Use evenly spaced recipient ranks; the top-10 measures give the early-curve detail.
  const x = (rank) => left + rank * (right - left) / ranked.length;
  line(ctx, [[left, y(0)], ...ranked.map((row, index) => [x(index + 1), y(row.cumulative)])], colors.teal, 2.5);
  const ticks = [...new Set([0, ...[.25, .5, .75, 1].map((fraction) => Math.round(ranked.length * fraction))])];
  for (const value of ticks) text(ctx, count(value), x(value), bottom + 17, { align: "center" });
}
