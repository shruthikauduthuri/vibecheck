import { writeFileSync, mkdirSync } from "node:fs";
import { deflateSync } from "node:zlib";

const width = 960;
const height = 540;
const raw = Buffer.alloc((width * 4 + 1) * height);

function pixelOffset(x, y) {
  return y * (width * 4 + 1) + 1 + x * 4;
}

function setPixel(x, y, color) {
  if (x < 0 || y < 0 || x >= width || y >= height) return;
  const offset = pixelOffset(x, y);
  raw[offset] = color[0];
  raw[offset + 1] = color[1];
  raw[offset + 2] = color[2];
  raw[offset + 3] = color[3] ?? 255;
}

function blendPixel(x, y, color, alpha = 1) {
  if (x < 0 || y < 0 || x >= width || y >= height) return;
  const offset = pixelOffset(x, y);
  const inv = 1 - alpha;
  raw[offset] = Math.round(raw[offset] * inv + color[0] * alpha);
  raw[offset + 1] = Math.round(raw[offset + 1] * inv + color[1] * alpha);
  raw[offset + 2] = Math.round(raw[offset + 2] * inv + color[2] * alpha);
  raw[offset + 3] = 255;
}

function drawRoundedRect(x, y, w, h, r, color, alpha = 1) {
  for (let yy = y; yy < y + h; yy += 1) {
    for (let xx = x; xx < x + w; xx += 1) {
      const dx = Math.max(x + r - xx, 0, xx - (x + w - r));
      const dy = Math.max(y + r - yy, 0, yy - (y + h - r));
      if (dx * dx + dy * dy <= r * r) blendPixel(xx, yy, color, alpha);
    }
  }
}

function drawLine(x1, y1, x2, y2, color, alpha = 1, thickness = 1) {
  const steps = Math.max(Math.abs(x2 - x1), Math.abs(y2 - y1));
  for (let i = 0; i <= steps; i += 1) {
    const t = i / steps;
    const x = Math.round(x1 + (x2 - x1) * t);
    const y = Math.round(y1 + (y2 - y1) * t);
    for (let ox = -thickness; ox <= thickness; ox += 1) {
      for (let oy = -thickness; oy <= thickness; oy += 1) {
        blendPixel(x + ox, y + oy, color, alpha);
      }
    }
  }
}

function drawTextLines(x, y, lengths, color) {
  lengths.forEach((length, index) => {
    drawRoundedRect(x, y + index * 24, length, 8, 4, color, 0.74);
  });
}

for (let y = 0; y < height; y += 1) {
  raw[y * (width * 4 + 1)] = 0;
  for (let x = 0; x < width; x += 1) {
    const nx = x / width;
    const ny = y / height;
    const glow = Math.sin((nx * 5.2 + ny * 4.8) * Math.PI) * 10;
    setPixel(x, y, [
      Math.round(15 + nx * 18 + glow * 0.2),
      Math.round(15 + ny * 20),
      Math.round(28 + nx * 35 + ny * 18),
      255
    ]);
  }
}

for (let x = -120; x < width + 120; x += 48) {
  drawLine(x, 0, x + 220, height, [124, 58, 237], 0.08, 1);
}

drawRoundedRect(64, 56, 370, 120, 16, [124, 58, 237], 0.32);
drawRoundedRect(88, 82, 110, 16, 8, [249, 250, 251], 0.84);
drawTextLines(88, 116, [270, 210], [249, 250, 251]);

drawRoundedRect(520, 72, 340, 112, 16, [236, 72, 153], 0.34);
drawRoundedRect(548, 98, 94, 16, 8, [249, 250, 251], 0.84);
drawTextLines(548, 132, [230, 170], [249, 250, 251]);

drawRoundedRect(138, 226, 430, 132, 16, [16, 185, 129], 0.3);
drawRoundedRect(166, 254, 140, 16, 8, [249, 250, 251], 0.84);
drawTextLines(166, 290, [300, 248, 190], [249, 250, 251]);

drawRoundedRect(610, 278, 250, 96, 16, [34, 211, 238], 0.28);
drawRoundedRect(636, 306, 88, 16, 8, [249, 250, 251], 0.84);
drawTextLines(636, 338, [154, 108], [249, 250, 251]);

drawRoundedRect(88, 410, 772, 52, 14, [245, 158, 11], 0.2);
drawTextLines(118, 428, [280], [249, 250, 251]);
drawTextLines(510, 428, [220], [249, 250, 251]);

for (let i = 0; i < 90; i += 1) {
  const x = (i * 127) % width;
  const y = (i * 79) % height;
  drawRoundedRect(x, y, 3 + (i % 3), 3 + (i % 3), 2, [249, 250, 251], 0.18);
}

const crcTable = new Uint32Array(256).map((_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) {
    c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  }
  return c >>> 0;
});

function crc32(buffer) {
  let c = 0xffffffff;
  for (const byte of buffer) {
    c = crcTable[(c ^ byte) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function chunk(type, data) {
  const name = Buffer.from(type);
  const output = Buffer.alloc(12 + data.length);
  output.writeUInt32BE(data.length, 0);
  name.copy(output, 4);
  data.copy(output, 8);
  output.writeUInt32BE(crc32(Buffer.concat([name, data])), 8 + data.length);
  return output;
}

const header = Buffer.alloc(13);
header.writeUInt32BE(width, 0);
header.writeUInt32BE(height, 4);
header[8] = 8;
header[9] = 6;
header[10] = 0;
header[11] = 0;
header[12] = 0;

const png = Buffer.concat([
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
  chunk("IHDR", header),
  chunk("IDAT", deflateSync(raw)),
  chunk("IEND", Buffer.alloc(0))
]);

mkdirSync("public", { recursive: true });
writeFileSync("public/vibegrid.png", png);
console.log("Generated public/vibegrid.png");
