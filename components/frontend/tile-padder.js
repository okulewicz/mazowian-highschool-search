// Renders each 256 px tile from a larger static image centred on it and crops the middle,
// so labels that cross a tile edge are drawn whole instead of being cut off.
const http = require("node:http");
const sharp = require("sharp");

const SIZE = 256;
const PAD = 192;
const RENDERER = "http://127.0.0.1:8082";
const route = /^\/styles\/([0-9a-f]{64})\/256\/([1-9]|1[0-7])\/(\d{1,5})\/(\d{1,5})\.png$/;

function center(z, x, y) {
  const n = 2 ** z;
  const lon = ((x + 0.5) / n) * 360 - 180;
  const lat = (Math.atan(Math.sinh(Math.PI * (1 - (2 * (y + 0.5)) / n))) * 180) / Math.PI;
  return { lon, lat };
}

http.createServer(async (req, res) => {
  const match = route.exec(new URL(req.url, "http://localhost").pathname);
  if (req.method !== "GET" || !match) {
    res.writeHead(404).end();
    return;
  }
  const [, version, z, x, y] = match;
  const { lon, lat } = center(+z, +x, +y);
  const size = SIZE + 2 * PAD;
  try {
    const upstream = await fetch(`${RENDERER}/styles/${version}/static/${lon},${lat},${z - 1}/${size}x${size}.png`);
    if (!upstream.ok) {
      res.writeHead(upstream.status).end();
      return;
    }
    const png = await sharp(Buffer.from(await upstream.arrayBuffer()))
      .extract({ left: PAD, top: PAD, width: SIZE, height: SIZE })
      .png()
      .toBuffer();
    res.writeHead(200, { "Content-Type": "image/png", "Content-Length": png.length }).end(png);
  } catch {
    res.writeHead(502).end();
  }
}).listen(8083, "127.0.0.1");
