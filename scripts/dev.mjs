import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import process from "node:process";

const isWindows = process.platform === "win32";
const localPython = path.resolve(
  isWindows ? ".venv/Scripts/python.exe" : ".venv/bin/python",
);
const python = existsSync(localPython) ? localPython : isWindows ? "python" : "python3";
const nextCli = path.resolve("node_modules/next/dist/bin/next");

if (!existsSync(nextCli)) {
  console.error("Next.js is not installed. Run npm ci first.");
  process.exit(1);
}

const children = [
  spawn(python, ["-m", "uvicorn", "web_backend.app.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload"], {
    cwd: process.cwd(),
    env: { ...process.env, PYTHONPATH: process.cwd() },
    stdio: "inherit",
    detached: !isWindows,
  }),
  spawn(process.execPath, [nextCli, "dev"], {
    cwd: process.cwd(),
    env: process.env,
    stdio: "inherit",
    detached: !isWindows,
  }),
];

let stopping = false;
let shutdownTimer;

function signalChild(child, signal) {
  if (!child.pid) return;
  try {
    if (!isWindows) {
      process.kill(-child.pid, signal);
    } else {
      child.kill(signal);
    }
  } catch (error) {
    if (error.code !== "ESRCH") throw error;
  }
}

function stopAll(signal, exitCode) {
  if (stopping) return;
  stopping = true;
  process.exitCode = exitCode;
  for (const child of children) signalChild(child, signal);
  shutdownTimer = setTimeout(() => {
    for (const child of children) signalChild(child, "SIGKILL");
  }, 5000);
  shutdownTimer.unref();
}

for (const child of children) {
  child.on("error", (error) => {
    console.error(`Could not start a development service: ${error.message}`);
    stopAll("SIGTERM", 1);
  });
  child.on("exit", (code) => {
    if (!stopping) stopAll("SIGTERM", code || 1);
    if (children.every((running) => running.exitCode !== null)) {
      clearTimeout(shutdownTimer);
    }
  });
}

process.on("SIGINT", () => stopAll("SIGINT", 130));
process.on("SIGTERM", () => stopAll("SIGTERM", 143));
