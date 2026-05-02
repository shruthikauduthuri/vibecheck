import { existsSync } from "node:fs";
import { spawn } from "node:child_process";
import process from "node:process";

const python = existsSync(".venv/bin/python") ? ".venv/bin/python" : "python3";

const children = [
  spawn(python, ["backend/app.py"], { stdio: "inherit" }),
  spawn("npm", ["run", "dev:frontend"], { stdio: "inherit" })
];

function shutdown(signal) {
  for (const child of children) {
    if (!child.killed) child.kill(signal);
  }
  process.exit(0);
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

for (const child of children) {
  child.on("exit", (code) => {
    if (code && code !== 0) {
      shutdown("SIGTERM");
    }
  });
}
