/**
 * A workspace record's sync across a change of layout: a subscription that
 * arrives after the sync stopped is closed, what a write reports back is not
 * marked unsent, and two waiting writes never run at once.
 */

import { describe, expect, it, vi } from "vitest";
import { RemoteRecord, type UserDataConnection } from "../shell/sync";
import { SHELL_SCHEMA, type ShellRecord } from "../shell/storage";

const record = (patch: Partial<ShellRecord> = {}): ShellRecord => ({ schema: SHELL_SCHEMA, savedAt: 1, workspaces: {}, ...patch });
const toolbar = { dock: "left", x: 1, y: 1, collapsed: false, mode: "icons", vertical: false, singleRow: false } as const;

describe("stopping a sync", () => {
  it("closes a subscription that resolves afterwards, and delivers nothing from it", async () => {
    let resolve!: (unsubscribe: () => void) => void;
    let deliver!: (event: { value: unknown }) => void;
    const unsubscribe = vi.fn();
    const conn: UserDataConnection = {
      sendMessagePromise: vi.fn(),
      subscribeMessage: vi.fn((cb: (event: never) => void) => {
        deliver = cb as never;
        return new Promise<() => void>((done) => { resolve = done; });
      }) as unknown as UserDataConnection["subscribeMessage"],
    };
    const first = vi.fn();
    const sync = new RemoteRecord(conn, "desktop", "w", () => record(), vi.fn());
    const started = sync.start(first);
    sync.stop();
    resolve(unsubscribe);
    await started;
    deliver({ value: record({ rev: 9 }) });
    expect(unsubscribe).toHaveBeenCalledOnce();
    expect(first).not.toHaveBeenCalled();
  });
});

describe("writing", () => {
  function held() {
    const writes: ShellRecord[] = [];
    const release: Array<() => void> = [];
    const conn: UserDataConnection = {
      sendMessagePromise: vi.fn((message: Record<string, unknown>) => {
        writes.push(message.value as ShellRecord);
        return new Promise<never>((done) => { release.push(done as () => void); });
      }) as unknown as UserDataConnection["sendMessagePromise"],
      subscribeMessage: vi.fn(async (cb: (event: never) => void) => { cb({ value: null } as never); return () => undefined; }),
    };
    return { conn, writes, release };
  }
  const settle = () => new Promise((done) => setTimeout(done, 0));

  it("reports a finished write as sent, so the next start can adopt a newer stored copy", async () => {
    const { conn, release } = held();
    const pending: boolean[] = [];
    const sync: RemoteRecord = new RemoteRecord(conn, "desktop", "w", () => record({ toolbar }), () => pending.push(sync.hasPending()));
    await sync.start(() => {});
    sync.schedule(["toolbar"]);
    const done = sync.flush();
    release[0]();
    await done;
    expect(pending).toEqual([false]);
    sync.stop();
  });

  it("runs one write at a time, and keeps what changed during a write in what it reports", async () => {
    const { conn, writes, release } = held();
    let local = record({ toolbar });
    const reported: ShellRecord[] = [];
    const sync = new RemoteRecord(conn, "desktop", "w", () => local, (stored) => reported.push(stored));
    await sync.start(() => {});
    sync.schedule(["toolbar"]);
    const first = sync.flush();
    local = record({ toolbar: { ...toolbar, dock: "right" } });
    sync.schedule(["toolbar"]);
    const second = sync.flush();
    const third = sync.flush();
    await settle();
    expect(writes).toHaveLength(1);
    release[0]();
    await first;
    expect(reported[0].toolbar?.dock).toBe("right");
    await settle();
    expect(writes).toHaveLength(2);
    release[1]();
    await Promise.all([second, third]);
    expect(writes).toHaveLength(2);
    sync.stop();
  });
});
