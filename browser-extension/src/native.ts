import { PROTOCOL, parseFromHost } from './protocol';
import type { Command, FromHost, ToHost } from './protocol';


export interface Port {
  postMessage(message: unknown): void;
  disconnect(): void;
  onMessage: { addListener(cb: (message: unknown) => void): void };
  onDisconnect: { addListener(cb: () => void): void };
}

export type LinkState =
  | { kind: 'off' }
  | { kind: 'connecting' }
  | { kind: 'connected' }
  | { kind: 'unavailable'; code: string; message: string };

export interface Timers {
  set(fn: () => void, ms: number): unknown;
  clear(handle: unknown): void;
}

export interface LinkHandlers {
  onCommand(cmd: Command): void;
  onState(state: LinkState): void;
}

export const BACKOFF_MS = [500, 1000, 2000, 4000, 8000];

const PERMANENT_ERRORS = new Set(['protocol_mismatch', 'bad_hello']);


export function explain(lastError: string | undefined): { code: string; message: string } {
  const m = lastError ?? '';
  if (/not found/i.test(m)) {
    return { code: 'host_missing', message: 'The Wisp native host is not installed.' };
  }
  if (/forbidden/i.test(m)) {
    return { code: 'host_forbidden', message: 'The native host does not list this extension.' };
  }
  return { code: 'host_exited', message: 'The Wisp native host stopped.' };
}


export class NativeLink {
  private port: Port | null = null;
  private state: LinkState = { kind: 'off' };
  private attempts = 0;
  private timer: unknown = null;
  private wanted = false;
  private failure: { code: string; message: string } | null = null;

  constructor(
    private connect: () => Port,
    private handlers: LinkHandlers,
    private timers: Timers,
    private lastError: () => string | undefined,
    private version: string,
  ) {}

  get current(): LinkState {
    return this.state;
  }

  
  start(): void {
    this.wanted = true;
    this.attempts = 0;
    this.failure = null;
    this.open();
  }

  
  stop(): void {
    this.wanted = false;
    this.cancelTimer();
    const p = this.port;
    this.port = null;
    if (p) {
      try {
        p.postMessage({ t: 'bye' } satisfies ToHost);
        p.disconnect();
      } catch {
        
      }
    }
    this.set({ kind: 'off' });
  }

  send(msg: ToHost): boolean {
    if (!this.port || this.state.kind !== 'connected') return false;
    try {
      this.port.postMessage(msg);
      return true;
    } catch {
      return false;
    }
  }

  private set(s: LinkState): void {
    this.state = s;
    this.handlers.onState(s);
  }

  private cancelTimer(): void {
    if (this.timer !== null) this.timers.clear(this.timer);
    this.timer = null;
  }

  private open(): void {
    if (!this.wanted || this.port) return;
    this.set({ kind: 'connecting' });
    let port: Port;
    try {
      port = this.connect();
    } catch (e) {
      this.failure = explain(e instanceof Error ? e.message : String(e));
      this.afterDrop();
      return;
    }
    this.port = port;
    port.onMessage.addListener((raw) => this.onMessage(port, raw));
    port.onDisconnect.addListener(() => this.onDisconnect(port));
    port.postMessage({ t: 'hello', v: PROTOCOL, ext: this.version } satisfies ToHost);
  }

  private onMessage(port: Port, raw: unknown): void {
    if (port !== this.port) return;
    const msg: FromHost | null = parseFromHost(raw);
    if (!msg) return;
    if (msg.t === 'hello_ok') {
      if (msg.v !== PROTOCOL) {
        this.failPermanent(port, {
          code: 'protocol_mismatch',
          message: `host protocol v${msg.v} is not supported; extension supports v${PROTOCOL}`,
        });
        return;
      }
      this.attempts = 0;
      this.failure = null;
      this.set({ kind: 'connected' });
    } else if (msg.t === 'error') {
      const failure = { code: msg.code, message: msg.message };
      this.failure = failure;
      if (PERMANENT_ERRORS.has(msg.code)) this.failPermanent(port, failure);
    } else if (msg.t === 'cmd') {
      this.handlers.onCommand(msg.cmd);
    }
  }

  private failPermanent(port: Port, failure: { code: string; message: string }): void {
    if (port !== this.port) return;
    // Reconnecting cannot fix a protocol mismatch. Surface it once and wait
    // for the user to reconnect after updating one side.
    this.wanted = false;
    this.port = null;
    this.cancelTimer();
    try {
      port.disconnect();
    } catch {
      // Port already closed by the browser; the error is still reported.
    }
    this.set({ kind: 'unavailable', code: failure.code, message: failure.message });
  }

  private onDisconnect(port: Port): void {
    if (port !== this.port) return;
    this.port = null;
    if (!this.failure) this.failure = explain(this.lastError());
    this.afterDrop();
  }

  private afterDrop(): void {
    if (!this.wanted) return;
    const delay = BACKOFF_MS[this.attempts];
    if (delay === undefined) {
      const f = this.failure ?? explain(undefined);
      this.set({ kind: 'unavailable', code: f.code, message: f.message });
      return;
    }
    this.attempts += 1;
    this.set({ kind: 'connecting' });
    this.cancelTimer();
    this.timer = this.timers.set(() => {
      this.timer = null;
      this.open();
    }, delay);
  }
}
