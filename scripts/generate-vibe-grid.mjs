import fs from "node:fs";
import zlib from "node:zlib";

const width = 1100;
const height = 1200;
const raw = Buffer.alloc((width * 4 + 1) * height);

function rgb(hex) {
  const value = hex.replace("#", "");
  return [
    Number.parseInt(value.slice(0, 2), 16),
    Number.parseInt(value.slice(2, 4), 16),
    Number.parseInt(value.slice(4, 6), 16),
  ];
}

function mix(a, b, amount) {
  return a.map((channel, index) => Math.round(channel + (b[index] - channel) * amount));
}

function setPixel(x, y, color, alpha = 1) {
  if (x < 0 || y < 0 || x >= width || y >= height) return;
  const index = y * (width * 4 + 1) + 1 + x * 4;
  const inverse = 1 - alpha;
  raw[index] = Math.round(color[0] * alpha + raw[index] * inverse);
  raw[index + 1] = Math.round(color[1] * alpha + raw[index + 1] * inverse);
  raw[index + 2] = Math.round(color[2] * alpha + raw[index + 2] * inverse);
  raw[index + 3] = 255;
}

function drawRoundedRect(x, y, rectWidth, rectHeight, radius, fill, alpha, border, borderAlpha = 0.8) {
  for (let yy = 0; yy < rectHeight; yy += 1) {
    for (let xx = 0; xx < rectWidth; xx += 1) {
      const left = xx < radius ? radius - xx : 0;
      const right = xx >= rectWidth - radius ? xx - (rectWidth - radius - 1) : 0;
      const top = yy < radius ? radius - yy : 0;
      const bottom = yy >= rectHeight - radius ? yy - (rectHeight - radius - 1) : 0;
      const dx = Math.max(left, right);
      const dy = Math.max(top, bottom);
      if (dx * dx + dy * dy > radius * radius) continue;

      const edge = xx < 3 || yy < 3 || xx >= rectWidth - 3 || yy >= rectHeight - 3;
      setPixel(x + xx, y + yy, edge ? border : fill, edge ? borderAlpha : alpha);
    }
  }
}

function drawLine(x1, y1, x2, y2, color, alpha = 0.8, thickness = 4) {
  const steps = Math.max(Math.abs(x2 - x1), Math.abs(y2 - y1));
  for (let step = 0; step <= steps; step += 1) {
    const t = step / steps;
    const x = Math.round(x1 + (x2 - x1) * t);
    const y = Math.round(y1 + (y2 - y1) * t);
    for (let yy = -thickness; yy <= thickness; yy += 1) {
      for (let xx = -thickness; xx <= thickness; xx += 1) {
        const dist = Math.sqrt(xx * xx + yy * yy);
        if (dist <= thickness) {
          setPixel(x + xx, y + yy, color, alpha * (1 - dist / (thickness + 1)));
        }
      }
    }
  }
}

const base = rgb("#10101d");
const purple = rgb("#7c3aed");
const pink = rgb("#ec4899");
const green = rgb("#10b981");
const ink = rgb("#1a1a2e");
const border = rgb("#f9fafb");

for (let y = 0; y < height; y += 1) {
  raw[y * (width * 4 + 1)] = 0;
  for (let x = 0; x < width; x += 1) {
    const nx = x / width;
    const ny = y / height;
    const diagonal = (nx + ny) / 2;
    let color = mix(base, rgb("#231537"), diagonal * 0.85);

    const glowA = Math.max(0, 1 - Math.hypot(nx - 0.22, ny - 0.22) * 2.4);
    const glowB = Math.max(0, 1 - Math.hypot(nx - 0.86, ny - 0.64) * 2.2);
    const glowC = Math.max(0, 1 - Math.hypot(nx - 0.52, ny - 0.9) * 2.5);
    color = mix(color, purple, glowA * 0.35);
    color = mix(color, pink, glowB * 0.27);
    color = mix(color, green, glowC * 0.2);

    const grid = (x % 64 === 0 || y % 64 === 0) ? 18 : 0;
    const grain = Math.round((Math.sin(x * 12.9898 + y * 78.233) * 43758.5453 % 1) * 12);
    setPixel(x, y, color.map((channel) => Math.max(0, Math.min(255, channel + grid + grain))), 1);
  }
}

drawLine(120, 210, 880, 90, purple, 0.45, 6);
drawLine(260, 1030, 960, 710, green, 0.34, 5);
drawLine(760, 250, 1000, 980, pink, 0.32, 5);

drawRoundedRect(90, 140, 560, 168, 24, ink, 0.72, border, 0.12);
drawRoundedRect(130, 190, 250, 18, 9, purple, 0.58, purple, 0.58);
drawRoundedRect(130, 232, 390, 15, 8, border, 0.18, border, 0.18);
drawRoundedRect(130, 262, 310, 15, 8, border, 0.13, border, 0.13);

drawRoundedRect(430, 430, 570, 190, 26, ink, 0.7, border, 0.11);
drawRoundedRect(475, 482, 360, 18, 9, pink, 0.52, pink, 0.52);
drawRoundedRect(475, 525, 430, 15, 8, border, 0.17, border, 0.17);
drawRoundedRect(475, 556, 300, 15, 8, border, 0.13, border, 0.13);

drawRoundedRect(130, 760, 650, 210, 28, ink, 0.68, border, 0.1);
drawRoundedRect(180, 820, 290, 18, 9, green, 0.5, green, 0.5);
drawRoundedRect(180, 865, 470, 15, 8, border, 0.18, border, 0.18);
drawRoundedRect(180, 898, 380, 15, 8, border, 0.13, border, 0.13);

for (let i = 0; i < 28; i += 1) {
  const x = Math.round((Math.sin(i * 4.7) * 0.5 + 0.5) * width);
  const y = Math.round((Math.cos(i * 2.9) * 0.5 + 0.5) * height);
  const color = [purple, pink, green][i % 3];
  drawRoundedRect(x - 4, y - 4, 8, 8, 4, color, 0.72, color, 0.72);
}

function pngChunk(type, data) {
  const typeBuffer = Buffer.from(type);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length, 0);
  const crcBuffer = Buffer.alloc(4);
  crcBuffer.writeUInt32BE(crc32(Buffer.concat([typeBuffer, data])), 0);
  return Buffer.concat([length, typeBuffer, data, crcBuffer]);
}

function crc32(buffer) {
  let crc = 0xffffffff;
  for (const byte of buffer) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) {
      crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

const header = Buffer.from("\x89PNG\r\n\x1a\n", "binary");
const ihdr = Buffer.alloc(13);
ihdr.writeUInt32BE(width, 0);
ihdr.writeUInt32BE(height, 4);
ihdr[8] = 8;
ihdr[9] = 6;
ihdr[10] = 0;
ihdr[11] = 0;
ihdr[12] = 0;

const png = Buffer.concat([
  header,
  pngChunk("IHDR", ihdr),
  pngChunk("IDAT", zlib.deflateSync(raw, { level: 9 })),
  pngChunk("IEND", Buffer.alloc(0)),
]);

fs.writeFileSync("src/assets/vibe-grid.png", png);
console.log("Generated src/assets/vibe-grid.png");
