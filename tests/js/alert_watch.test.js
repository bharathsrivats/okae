// Behaviour of the teacher console's safety alert watch. Plain Node, no dependencies:
//   node tests/js/alert_watch.test.js
const assert = require("node:assert");
const path = require("node:path");
const AlertWatch = require(path.join(__dirname, "..", "..", "app", "static", "js", "alert_watch.js"));

function harness(replies) {
  const log = { titles: [], counts: [], down: 0 };
  let i = 0;
  const watch = AlertWatch.create({
    baseTitle: "Teacher console",
    fetchCounts: async () => {
      const r = replies[Math.min(i++, replies.length - 1)];
      if (r instanceof Error) throw r;
      return r;
    },
    setTitle: (t) => log.titles.push(t),
    onCounts: (critical, panic, isNew) => log.counts.push({ critical, panic, isNew }),
    onDown: () => { log.down += 1; },
  });
  return { watch, log };
}
const ok = (panic, critical) => ({ ok: true, unreviewed_panic: panic, unreviewed_critical: critical });

(async () => {
  // 1. No alerts: the title is the plain title and the banner callback gets zeros.
  let h = harness([ok(0, 0)]);
  assert.strictEqual(await h.watch.tick(), "ok");
  assert.deepStrictEqual(h.log.titles, ["Teacher console"]);
  assert.deepStrictEqual(h.log.counts, [{ critical: 0, panic: 0, isNew: false }]);

  // 2. A panic alert that arrives while the console is open: count in the title, flagged as new.
  h = harness([ok(0, 0), ok(1, 1), ok(1, 1)]);
  await h.watch.tick(); await h.watch.tick(); await h.watch.tick();
  assert.strictEqual(h.log.titles[1], "(1) ⚠ Teacher console");
  assert.deepStrictEqual(h.log.counts[1], { critical: 1, panic: 1, isNew: true });
  assert.strictEqual(h.log.counts[2].isNew, false, "the same alert is not announced twice");

  // 2b. A count that goes down (the teacher reviewed it in another tab) is also a change: the feed must redraw.
  h = harness([ok(2, 2), ok(1, 1), ok(1, 1)]);
  await h.watch.tick(); await h.watch.tick(); await h.watch.tick();
  assert.strictEqual(h.log.counts[1].isNew, true, "a drop must redraw the feed too");
  assert.strictEqual(h.log.counts[2].isNew, false);

  // 3. Alerts that were already there when the page opened are shown but not called new.
  h = harness([ok(2, 3)]);
  await h.watch.tick();
  assert.strictEqual(h.log.titles[0], "(2) ⚠ Teacher console");
  assert.strictEqual(h.log.counts[0].isNew, false);

  // 4. Only non-panic critical events: a count without the warning sign.
  h = harness([ok(0, 2)]);
  await h.watch.tick();
  assert.strictEqual(h.log.titles[0], "(2) Teacher console");

  // 5. One failed check keeps the last known state; two in a row say plainly that nobody is watching.
  h = harness([ok(1, 1), new Error("network"), new Error("network"), ok(1, 1)]);
  await h.watch.tick();
  assert.strictEqual(await h.watch.tick(), "retry");
  assert.strictEqual(h.log.down, 0);
  assert.strictEqual(h.log.titles.length, 1, "one failure must not change what the teacher sees");
  assert.strictEqual(await h.watch.tick(), "down");
  assert.strictEqual(h.log.down, 1);
  assert.strictEqual(h.log.titles[1], "(!) Teacher console");
  assert.strictEqual(h.watch.isDown(), true);
  // ... and it recovers by itself when the server answers again.
  assert.strictEqual(await h.watch.tick(), "ok");
  assert.strictEqual(h.watch.isDown(), false);
  assert.strictEqual(h.log.titles[2], "(1) ⚠ Teacher console");

  // 6. A reply that is not the expected shape (signed out, error page, wrong types) is a failure, never "all clear".
  for (const bad of [{ ok: false }, { ok: true }, { ok: true, unreviewed_panic: "0", unreviewed_critical: 0 }, null, "<html>"]) {
    h = harness([bad, bad]);
    assert.strictEqual(await h.watch.tick(), "retry");
    assert.strictEqual(await h.watch.tick(), "down");
    assert.strictEqual(h.log.counts.length, 0, "a bad reply must never reach the banner as a count");
  }

  // 7. A throwing callback does not kill the watch.
  const w = AlertWatch.create({ baseTitle: "T", fetchCounts: async () => ok(1, 1), setTitle: () => {},
    onCounts: () => { throw new Error("render bug"); }, onDown: () => {} });
  assert.strictEqual(await w.tick(), "ok");

  assert.strictEqual(AlertWatch.titleFor("X", 0, 0, false), "X");
  console.log("alert_watch: all checks passed");
})().catch((e) => { console.error(e); process.exit(1); });
