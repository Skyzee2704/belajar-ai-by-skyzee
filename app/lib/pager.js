// Nomor halaman ringkas format Sky: dua halaman pertama, titik-titik,
// dua halaman terakhir. Halaman aktif di tengah tetap kelihatan.
// Contoh halaman 40 dari 72: 1 2 … 40 … 71 72.
export function pageWindow(current, total) {
  if (total <= 6) {
    return Array.from({ length: total }, (_, i) => i + 1);
  }
  const keep = [...new Set([1, 2, total - 1, total, current])]
    .filter((n) => n >= 1 && n <= total)
    .sort((a, b) => a - b);
  const out = [];
  for (const n of keep) {
    const prev = out[out.length - 1];
    if (typeof prev === 'number' && n - prev === 2) out.push(prev + 1);
    else if (typeof prev === 'number' && n - prev > 2) out.push('…');
    out.push(n);
  }
  return out;
}
