import assert from "node:assert/strict";
import { test } from "node:test";

import { readLink } from "../src/lib/links.ts";
import { decimals, formatMoney, parseTyped, share } from "../src/lib/money.ts";

const SITE = "https://stay.example";

test("only Diyneco's own codes and screens open", () => {
  assert.deepEqual(readLink(`${SITE}/table#t=abc.def`, SITE), { screen: "table", token: "abc.def" });
  assert.deepEqual(readLink(`${SITE}/my-stay#code=ABCD2345`, SITE), { screen: "stay", code: "ABCD2345" });
  assert.deepEqual(readLink("abcd-2345", SITE), { screen: "stay", code: "ABCD2345" });
  assert.deepEqual(readLink("/my-stay", SITE), { screen: "path", path: "/my-stay" });
  for (const bad of ["https://evil.example/table#t=abc", `${SITE}.evil.example/table#t=abc`, "javascript:alert(1)", "//evil.example", "/admin", "tel:123", `${SITE}/table`, ""]) {
    assert.equal(readLink(bad, SITE), null, bad);
  }
});

test("typed amounts are exact minor units", () => {
  assert.equal(parseTyped("19.99", "ZAR"), 1999);
  assert.equal(parseTyped("1 250,5", "ZAR"), 125050);
  assert.equal(parseTyped("0.29", "ZAR"), 29);
  assert.equal(parseTyped("500", "UGX"), 500);
  for (const bad of ["", "-5", "1.999", "1,000.00", "5.5e3", "abc"]) assert.equal(parseTyped(bad, "ZAR"), null, bad);
  assert.equal(parseTyped("5.5", "UGX"), null);
});

test("shares always cover the bill", () => {
  for (const due of [100, 17950, 1]) for (const n of [2, 3, 4]) assert.ok(share(due, n) * n >= due);
});

test("money shows the currency's own decimals", () => {
  assert.equal(decimals("UGX"), 0);
  assert.match(formatMoney({ amount_minor: 1999, currency: "ZAR" }, "en"), /19\.99/);
  assert.match(formatMoney({ amount_minor: 1500, currency: "UGX" }, "en"), /1,500$/);
});
