import { readFileSync } from "node:fs";
import { Network } from "@ovic-labs/eon-ers";
const [path, pin, count] = process.argv.slice(2);
try {
  const start = performance.now();
  const net = new Network(readFileSync(path), pin, true);
  const load = performance.now() - start;
  const [q, stamp, ...values] = readFileSync(0, "utf8")
    .trim()
    .split(/\s+/)
    .map(Number);
  const x = new Float64Array(values);
  let result = net.predict(x, q, stamp);
  const times = [];
  for (let i = 0; i < Number(count); i++) {
    const t = performance.now();
    result = net.predict(x, q, stamp);
    times.push(performance.now() - t);
  }
  net.close();
  console.log(
    JSON.stringify({ result, load, times, usage: process.resourceUsage() }),
  );
} catch (e) {
  console.error(e.code);
  process.exitCode = 5;
}
