// A small QR code encoder for the Get the app panel, ported unchanged from
// Genus_dk/installer-pulse/public/qr.js (where test/qr.test.js checks every square against codes made by
// another encoder). It turns the app's address into the squares a phone camera reads.
// No library, nothing fetched, nothing sent. Byte mode only, versions 1 to 10 (up to 213 characters at
// level M), far more than an address needs.
/* eslint-disable */
  const LEVELS = { L: 0, M: 1, Q: 2, H: 3 };
  const FORMAT_BITS = [1, 0, 3, 2];              // the two bits the format information carries for L, M, Q, H
  const MAX_VERSION = 10;
  // Error-correction codewords in each block, and the number of blocks, by level then version (1 to 10).
  const ECC_PER_BLOCK = [
    [7, 10, 15, 20, 26, 18, 20, 24, 30, 18],
    [10, 16, 26, 18, 24, 16, 18, 22, 22, 26],
    [13, 22, 18, 26, 18, 24, 18, 22, 20, 24],
    [17, 28, 22, 16, 22, 28, 26, 26, 24, 28]
  ];
  const BLOCKS = [
    [1, 1, 1, 1, 1, 2, 2, 2, 2, 4],
    [1, 1, 1, 2, 2, 4, 4, 4, 5, 5],
    [1, 1, 2, 2, 4, 4, 6, 6, 8, 8],
    [1, 1, 2, 4, 4, 4, 5, 6, 8, 8]
  ];

  const sizeOf = ver => ver * 4 + 17;

  // How many whole codewords fit in the squares that are not part of a fixed pattern.
  function rawCodewords(ver) {
    let bits = (16 * ver + 128) * ver + 64;
    if (ver >= 2) {
      const n = Math.floor(ver / 7) + 2;
      bits -= (25 * n - 10) * n - 55;
      if (ver >= 7) bits -= 36;
    }
    return Math.floor(bits / 8);
  }
  const dataCodewords = (ver, lvl) => rawCodewords(ver) - ECC_PER_BLOCK[lvl][ver - 1] * BLOCKS[lvl][ver - 1];

  function alignmentCentres(ver) {
    if (ver === 1) return [];
    const n = Math.floor(ver / 7) + 2, size = sizeOf(ver);
    const step = Math.ceil((ver * 4 + 4) / (n * 2 - 2)) * 2;
    const out = [6];
    for (let pos = size - 7; out.length < n; pos -= step) out.splice(1, 0, pos);
    return out;
  }

  // Reed-Solomon arithmetic over GF(256) with the polynomial 0x11D.
  function mul(x, y) {
    let z = 0;
    for (let i = 7; i >= 0; i--) {
      z = (z << 1) ^ ((z >>> 7) * 0x11D);
      z ^= ((y >>> i) & 1) * x;
    }
    return z;
  }
  function divisor(degree) {
    const out = new Array(degree).fill(0);
    out[degree - 1] = 1;
    let root = 1;
    for (let i = 0; i < degree; i++) {
      for (let j = 0; j < degree; j++) {
        out[j] = mul(out[j], root);
        if (j + 1 < degree) out[j] ^= out[j + 1];
      }
      root = mul(root, 2);
    }
    return out;
  }
  function remainder(data, div) {
    const out = new Array(div.length).fill(0);
    for (const b of data) {
      const factor = b ^ out.shift();
      out.push(0);
      for (let i = 0; i < div.length; i++) out[i] ^= mul(div[i], factor);
    }
    return out;
  }

  // The text as codewords: mode, length, the bytes, a terminator, then padding to the full count.
  function encodeData(bytes, ver, lvl) {
    const bits = [];
    const push = (value, len) => { for (let i = len - 1; i >= 0; i--) bits.push((value >>> i) & 1); };
    push(4, 4);
    push(bytes.length, ver < 10 ? 8 : 16);
    for (const b of bytes) push(b, 8);
    const capacity = dataCodewords(ver, lvl) * 8;
    push(0, Math.min(4, capacity - bits.length));
    push(0, (8 - bits.length % 8) % 8);
    for (let pad = 0xEC; bits.length < capacity; pad ^= 0xEC ^ 0x11) push(pad, 8);
    const out = [];
    for (let i = 0; i < bits.length; i += 8) out.push(bits.slice(i, i + 8).reduce((a, b) => (a << 1) | b, 0));
    return out;
  }

  // Split into blocks, add each block's error correction, and interleave them.
  function withErrorCorrection(data, ver, lvl) {
    const blocks = BLOCKS[lvl][ver - 1], ecc = ECC_PER_BLOCK[lvl][ver - 1], raw = rawCodewords(ver);
    const short = blocks - raw % blocks, shortLen = Math.floor(raw / blocks);
    const div = divisor(ecc), parts = [];
    for (let i = 0, k = 0; i < blocks; i++) {
      const len = shortLen - ecc + (i < short ? 0 : 1);
      const block = data.slice(k, k + len);
      k += len;
      parts.push({ data: block, ecc: remainder(block, div) });
    }
    const out = [];
    for (let i = 0; i <= shortLen - ecc; i++) for (const p of parts) if (i < p.data.length) out.push(p.data[i]);
    for (let i = 0; i < ecc; i++) for (const p of parts) out.push(p.ecc[i]);
    return out;
  }

  const MASKS = [
    (x, y) => (x + y) % 2 === 0,
    (x, y) => y % 2 === 0,
    (x, y) => x % 3 === 0,
    (x, y) => (x + y) % 3 === 0,
    (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0,
    (x, y) => x * y % 2 + x * y % 3 === 0,
    (x, y) => (x * y % 2 + x * y % 3) % 2 === 0,
    (x, y) => ((x + y) % 2 + x * y % 3) % 2 === 0
  ];

  // The fixed patterns, with the data laid in around them. `fixed` marks the squares no mask may touch.
  function layout(codewords, ver) {
    const size = sizeOf(ver);
    const rows = Array.from({ length: size }, () => new Array(size).fill(0));
    const fixed = Array.from({ length: size }, () => new Array(size).fill(false));
    const set = (x, y, dark) => { rows[y][x] = dark ? 1 : 0; fixed[y][x] = true; };

    for (let i = 0; i < size; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
    for (const [cx, cy] of [[3, 3], [size - 4, 3], [3, size - 4]]) {
      for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
        const x = cx + dx, y = cy + dy, d = Math.max(Math.abs(dx), Math.abs(dy));
        if (x >= 0 && x < size && y >= 0 && y < size) set(x, y, d !== 2 && d !== 4);
      }
    }
    const centres = alignmentCentres(ver), last = centres.length - 1;
    centres.forEach((cy, i) => centres.forEach((cx, j) => {
      if ((i === 0 && j === 0) || (i === 0 && j === last) || (i === last && j === 0)) return;
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) set(cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
    }));
    writeFormat(rows, fixed, 0, 0);               // reserves the squares; the real bits go in once the mask is known
    if (ver >= 7) {
      let rem = ver;
      for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1F25);
      const bits = (ver << 12) | rem;
      for (let i = 0; i < 18; i++) {
        const dark = ((bits >>> i) & 1) === 1, a = size - 11 + i % 3, b = Math.floor(i / 3);
        set(a, b, dark); set(b, a, dark);
      }
    }

    let i = 0;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let vert = 0; vert < size; vert++) for (let j = 0; j < 2; j++) {
        const x = right - j, up = ((right + 1) & 2) === 0, y = up ? size - 1 - vert : vert;
        if (fixed[y][x] || i >= codewords.length * 8) continue;
        rows[y][x] = (codewords[i >>> 3] >>> (7 - (i & 7))) & 1;
        i++;
      }
    }
    return { rows, fixed };
  }

  function writeFormat(rows, fixed, lvl, mask) {
    const size = rows.length, data = (FORMAT_BITS[lvl] << 3) | mask;
    let rem = data;
    for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
    const bits = ((data << 10) | rem) ^ 0x5412;
    const set = (x, y, i) => { rows[y][x] = i < 0 ? 1 : (bits >>> i) & 1; fixed[y][x] = true; };
    for (let i = 0; i <= 5; i++) set(8, i, i);
    set(8, 7, 6); set(8, 8, 7); set(7, 8, 8);
    for (let i = 9; i < 15; i++) set(14 - i, 8, i);
    for (let i = 0; i < 8; i++) set(size - 1 - i, 8, i);
    for (let i = 8; i < 15; i++) set(8, size - 15 + i, i);
    set(8, size - 8, -1);                         // the one square that is always dark
  }

  function masked(base, lvl, mask) {
    const rows = base.rows.map(r => r.slice());
    const size = rows.length;
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (!base.fixed[y][x] && MASKS[mask](x, y)) rows[y][x] ^= 1;
    writeFormat(rows, base.fixed.map(r => r.slice()), lvl, mask);
    return rows;
  }

  // The standard's four penalties: long runs, 2 by 2 blocks, shapes that look like a finder, and balance.
  function penalty(rows) {
    const size = rows.length;
    let score = 0, dark = 0;
    const line = cells => {
      let run = 1;
      for (let i = 1; i <= size; i++) {
        if (i < size && cells[i] === cells[i - 1]) { run++; continue; }
        if (run >= 5) score += run - 2;
        run = 1;
      }
      const s = cells.join("");
      for (const shape of ["10111010000", "00001011101"]) for (let at = s.indexOf(shape); at >= 0; at = s.indexOf(shape, at + 1)) score += 40;
    };
    for (let y = 0; y < size; y++) line(rows[y]);
    for (let x = 0; x < size; x++) line(rows.map(r => r[x]));
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      dark += rows[y][x];
      if (x + 1 < size && y + 1 < size && rows[y][x] === rows[y][x + 1] && rows[y][x] === rows[y + 1][x] && rows[y][x] === rows[y + 1][x + 1]) score += 3;
    }
    const total = size * size;
    return score + (Math.ceil(Math.abs(dark * 20 - total * 10) / total) - 1) * 10;
  }

  // make("https://...") gives { version, level, mask, size, rows }: rows[y][x] is 1 for a dark square.
  // `mask` (0 to 7) is for tests; left out, the mask with the lowest penalty is used.
  function make(text, opts) {
    const o = opts || {}, level = o.level || "M", lvl = LEVELS[level];
    if (lvl === undefined) throw new Error("QR level must be L, M, Q or H");
    const bytes = Array.from(new TextEncoder().encode(String(text)));
    let ver = 1;
    while (ver <= MAX_VERSION && 4 + (ver < 10 ? 8 : 16) + bytes.length * 8 > dataCodewords(ver, lvl) * 8) ver++;
    if (ver > MAX_VERSION) throw new Error("Too long for a QR code here");
    const base = layout(withErrorCorrection(encodeData(bytes, ver, lvl), ver, lvl), ver);
    let mask = o.mask, rows;
    if (Number.isInteger(mask) && mask >= 0 && mask <= 7) rows = masked(base, lvl, mask);
    else {
      let best = Infinity;
      for (let m = 0; m < 8; m++) {
        const tryRows = masked(base, lvl, m), p = penalty(tryRows);
        if (p < best) { best = p; mask = m; rows = tryRows; }
      }
    }
    return { version: ver, level, mask, size: rows.length, rows };
  }

  // One SVG path for every dark square, each run of squares in a row drawn as one rectangle.
  // `border` is the quiet zone in squares; the drawing is size + 2 * border squares wide.
  function path(qr, border) {
    const b = border === undefined ? 4 : border;
    let d = "";
    qr.rows.forEach((row, y) => {
      for (let x = 0; x < qr.size; x++) {
        if (!row[x]) continue;
        let run = 1;
        while (x + run < qr.size && row[x + run]) run++;
        d += `M${x + b} ${y + b}h${run}v1h-${run}z`;
        x += run;
      }
    });
    return d;
  }


export const QR = { make, path, penalty };
export default QR;