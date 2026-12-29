import { execFile, spawn, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import net from 'node:net';
import readline from 'node:readline';
import fs from 'node:fs';
import path from 'node:path';

import {
  getDataDir,
  getFfmpegPaths,
  getProcessingServiceCommand,
} from './paths';

export class ProcessingServiceError extends Error {}

export interface ProcessingServiceHandle {
  baseUrl: string;
  token: string;
  stop: () => Promise<void>;
}

function findFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const address = server.address();
      if (address && typeof address === 'object') {
        const port = address.port;
        server.close(() => resolve(port));
      } else {
        server.close();
        reject(new ProcessingServiceError('Failed to allocate a free port'));
      }
    });
  });
}

const READY_LINE_PREFIX = 'REELFORGE_SERVICE_READY';
const STARTUP_TIMEOUT_MS = 25_000;
const MAX_STARTUP_ATTEMPTS = 3;

function terminateProcessTree(proc: ChildProcess): Promise<void> {
  return new Promise((resolve) => {
    if (proc.exitCode !== null || !proc.pid) {
      resolve();
      return;
    }
    if (process.platform === 'win32') {
      execFile(
        'taskkill',
        ['/F', '/T', '/PID', String(proc.pid)],
        { windowsHide: true, timeout: 5000 },
        () => resolve(),
      );
      return;
    }
    try {
      process.kill(proc.pid, 'SIGKILL');
    } catch {
      // process already exited
    }
    resolve();
  });
}

async function stopProcess(
  proc: ChildProcess,
  state: { killed: boolean },
): Promise<void> {
  if (state.killed) return;
  state.killed = true;
  if (proc.exitCode !== null) return;

  await new Promise<void>((resolveStop) => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      resolveStop();
    };
    proc.once('exit', finish);
    try {
      proc.kill();
    } catch {
      finish();
      return;
    }
    // Escalate to full process-tree termination if the service (or an FFmpeg
    // subprocess it spawned) does not exit within the grace period.
    const timer = setTimeout(() => {
      if (proc.exitCode === null) {
        void terminateProcessTree(proc).finally(finish);
      } else {
        finish();
      }
    }, 3000);
  });
}

function isBindConflictOutput(lines: string[]): boolean {
  const joined = lines.join('\n').toLowerCase();
  return (
    joined.includes('eaddrinuse') ||
    joined.includes('address already in use') ||
    joined.includes('10048') ||
    joined.includes('only one usage of each socket address')
  );
}

/**
 * Spawns the Python processing service as a child process with bounded
 * startup retries (handling the free-port race cleanly), structured log
 * forwarding, and guaranteed process-tree cleanup on shutdown. The bearer
 * token is generated fresh per launch and never written to disk.
 */
export async function startProcessingService(options: {
  onLog: (line: string) => void;
  onExit: (code: number | null) => void;
}): Promise<ProcessingServiceHandle> {
  const dataDir = getDataDir();
  fs.mkdirSync(dataDir, { recursive: true });

  const { ffmpegPath, ffprobePath } = getFfmpegPaths();
  if (!fs.existsSync(ffmpegPath) || !fs.existsSync(ffprobePath)) {
    throw new ProcessingServiceError(
      `Bundled ffmpeg/ffprobe binaries not found (expected ${ffmpegPath} and ${ffprobePath})`,
    );
  }

  const { command, args, cwd } = getProcessingServiceCommand();
  let lastError: Error | null = null;

  for (let attempt = 1; attempt <= MAX_STARTUP_ATTEMPTS; attempt++) {
    const port = await findFreePort();
    const token = randomBytes(32).toString('hex');
    const stderrTail: string[] = [];

    const env: NodeJS.ProcessEnv = {
      ...process.env,
      REELFORGE_DATA_DIR: dataDir,
      REELFORGE_FFMPEG_PATH: ffmpegPath,
      REELFORGE_FFPROBE_PATH: ffprobePath,
      REELFORGE_SERVICE_TOKEN: token,
      REELFORGE_SERVICE_HOST: '127.0.0.1',
      REELFORGE_SERVICE_PORT: String(port),
      PYTHONUNBUFFERED: '1',
      // Ensure system proxies never intercept local loopback IPC traffic.
      NO_PROXY: '127.0.0.1,localhost',
      no_proxy: '127.0.0.1,localhost',
    };

    const child: ChildProcess = spawn(command, args, {
      cwd,
      env,
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    const stopState = { killed: false };
    let readyResolved = false;

    try {
      const handle = await new Promise<ProcessingServiceHandle>(
        (resolve, reject) => {
          let settled = false;
          const timeout = setTimeout(() => {
            if (!settled) {
              settled = true;
              void stopProcess(child, stopState);
              reject(
                new ProcessingServiceError(
                  `Processing service did not become ready within ${STARTUP_TIMEOUT_MS / 1000}s (attempt ${attempt}/${MAX_STARTUP_ATTEMPTS})`,
                ),
              );
            }
          }, STARTUP_TIMEOUT_MS);

          const stdoutReader = readline.createInterface({
            input: child.stdout!,
          });
          stdoutReader.on('line', (line) => {
            options.onLog(line);
            if (!settled && line.startsWith(READY_LINE_PREFIX)) {
              settled = true;
              readyResolved = true;
              clearTimeout(timeout);
              resolve({
                baseUrl: `http://127.0.0.1:${port}`,
                token,
                stop: () => stopProcess(child, stopState),
              });
            }
          });

          const stderrReader = readline.createInterface({
            input: child.stderr!,
          });
          stderrReader.on('line', (line) => {
            stderrTail.push(line);
            if (stderrTail.length > 40) stderrTail.shift();
            options.onLog(line);
          });

          child.on('exit', (code) => {
            stdoutReader.close();
            stderrReader.close();
            if (readyResolved) {
              options.onExit(code);
            }
            if (!settled) {
              settled = true;
              clearTimeout(timeout);
              reject(
                new ProcessingServiceError(
                  `Processing service exited early with code ${code} (attempt ${attempt}/${MAX_STARTUP_ATTEMPTS})`,
                ),
              );
            }
          });

          child.on('error', (err) => {
            if (!settled) {
              settled = true;
              clearTimeout(timeout);
              reject(err);
            }
          });
        },
      );
      return handle;
    } catch (err) {
      lastError = err instanceof Error ? err : new Error(String(err));
      await stopProcess(child, stopState);
      const shouldRetry =
        attempt < MAX_STARTUP_ATTEMPTS &&
        (isBindConflictOutput(stderrTail) ||
          lastError.message.includes('exited early'));
      options.onLog(
        `[lifecycle] startup attempt ${attempt}/${MAX_STARTUP_ATTEMPTS} failed: ${lastError.message}${shouldRetry ? '; retrying on a new port' : ''}`,
      );
      if (!shouldRetry) break;
    }
  }

  throw (
    lastError ??
    new ProcessingServiceError(
      'Processing service failed to start after bounded retries',
    )
  );
}

export function resolvePythonLogDir(): string {
  return path.join(getDataDir(), 'logs');
}
