import { expect, test } from "@playwright/test";

import { accounts, confirmIfAsked, MARKETPLACE_URL, MERCHANT_URL, signIn, signInOwner } from "./accounts";

// Ordering from the table (D119, D120): a guest scans the table's code, is told about the 10%
// before ordering, orders onto the waiter's bill, asks for the bill with a tip and pays it on
// their phone through the test provider (D121).
test("a guest orders from the table, the waiter confirms it and the guest pays on their phone", async ({ page, browser }) => {
  test.setTimeout(600_000);
  await signInOwner(page);
  await page.goto(`${MERCHANT_URL}/settings`);
  await page.getByRole("tab", { name: "Online payments" }).click();
  const testProvider = page.getByRole("heading", { name: /Test/ }).locator("xpath=ancestor::*[.//button][1]");
  const connected = page.getByRole("button", { name: "Disconnect" });
  await expect(testProvider.getByRole("button", { name: "Connect" }).or(connected).first()).toBeVisible();
  if (!(await connected.isVisible())) {
    await testProvider.getByRole("button", { name: "Connect" }).click();
    await page.getByRole("dialog", { name: /^Connect/ }).getByRole("button", { name: "Check and connect" }).click();
    await confirmIfAsked(page, accounts.pin); // the Merchant app confirms with the PIN
    await expect(connected).toBeVisible();
  }
  await page.screenshot({ path: "test-results/pay-setup.png", fullPage: true });
  await page.goto(`${MERCHANT_URL}/reservations`);
  await page.getByRole("button", { name: "Set-up" }).click();
  await page.getByRole("button", { name: "Add a restaurant or venue" }).click();
  const outlet = page.getByRole("dialog", { name: "Add a restaurant or venue" });
  const name = `Garden Table ${Date.now() % 100_000}`;
  await outlet.getByLabel("Name").fill(name);
  await outlet.getByRole("button", { name: "Save" }).click();
  await expect(outlet).toBeHidden();
  const card = page.getByRole("heading", { name }).locator("xpath=ancestor::*[.//form][1]");
  await card.getByLabel("Label").fill("7");
  await card.getByLabel("Label").press("Enter");
  await expect(card.getByRole("cell", { name: "7", exact: true })).toBeVisible();
  const listed = page.waitForResponse((r) => r.url().endsWith("/table-codes"));
  await card.getByRole("button", { name: "Table QR codes" }).click();
  const { data } = (await (await listed).json()) as { data: { label: string; url: string }[] };
  await expect(page.getByAltText("QR code for table 7")).toBeVisible();
  const link = new URL(data[0]!.url);

  // The waiter opens a bill for the table.
  await page.goto(`${MERCHANT_URL}/service`);
  await expect(page.getByRole("button", { name: "New table bill" })).toBeVisible();
  const choose = page.getByLabel("Outlet"); // shown when the property has more than one
  if (await choose.isVisible()) await choose.selectOption({ label: name });
  await page.getByRole("button", { name: "New table bill" }).click();
  await page.getByRole("dialog", { name: "New table bill" }).getByRole("button", { name: "Open" }).click();
  await expect(page.getByRole("dialog", { name: /Table 7/ })).toBeVisible();

  // The guest scans the code: signing in brings them back to the same table.
  const guest = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await guest.goto(`${MARKETPLACE_URL}${link.pathname}${link.hash}`);
  await guest.waitForURL(/sign-in/);
  expect(guest.url()).not.toContain(link.hash.slice(3)); // the table's code stays out of the address
  await signIn(guest, accounts.traveller.email, accounts.traveller.password);
  await expect(guest.getByRole("heading", { name })).toBeVisible();
  await expect(guest.getByText(/10% service for the staff is added/)).toBeVisible();
  await guest.getByRole("button", { name: /Garden Burger/ }).click();
  await expect(guest.getByText(/beef, lettuce/)).toBeVisible();
  await guest.getByRole("button", { name: "Add", exact: true }).click();
  await guest.getByRole("button", { name: /Review order/ }).click();
  const review = guest.getByRole("dialog", { name: "Your order" });
  await expect(review.getByText("Service for the staff (10%)")).toBeVisible();
  await expect(review.getByText(/Your waiter confirms/)).toBeVisible();
  await guest.screenshot({ path: "test-results/table-review.png" });
  await review.getByRole("button", { name: /Place order · .*159[.,]50/ }).click();
  await expect(guest.getByText("Waiting for your waiter")).toBeVisible();

  // The waiter sees it was ordered on a phone and sends it.
  const bill = page.getByRole("dialog", { name: /Table 7/ });
  await expect(bill.getByText(/Guests ordered from their phone/)).toBeVisible({ timeout: 30_000 });
  await page.screenshot({ path: "test-results/table-waiter.png" });
  await bill.getByRole("button", { name: "Send to kitchen and bar" }).click();
  await expect(guest.getByText("Sent to the kitchen")).toBeVisible({ timeout: 30_000 });

  // The guest adds a tip of their choice and asks for the bill.
  await guest.getByPlaceholder(/Other amount/).fill("20");
  await guest.getByRole("button", { name: "OK" }).click();
  await guest.getByRole("button", { name: "Ask for the bill" }).click();
  await expect(guest.getByText("Your waiter is bringing the bill.")).toBeVisible();
  await guest.screenshot({ path: "test-results/table-bill.png", fullPage: true });
  await expect(bill.getByText(/asked for the bill and offered a tip of/)).toBeVisible({ timeout: 30_000 });

  // They pay it on their phone: no card field anywhere in Diyneco, only the provider's page.
  await expect(guest.locator("input[autocomplete^='cc-'], input[name*='card' i]")).toHaveCount(0);
  await guest.getByRole("button", { name: /^Pay .*179[.,]50/ }).click();
  await guest.waitForURL(/\/pay\/test/);
  await guest.screenshot({ path: "test-results/pay-test-provider.png" });
  await guest.getByRole("button", { name: "Simulate a successful payment" }).click();
  await expect(guest.getByRole("heading", { name: "Payment received" })).toBeVisible({ timeout: 60_000 });
  await guest.screenshot({ path: "test-results/pay-received.png" });
  await guest.emulateMedia({ colorScheme: "dark" });
  await guest.screenshot({ path: "test-results/pay-received-dark.png" });

  // Staff see it as paid, without a card number in sight.
  await page.goto(`${MERCHANT_URL}/payments`);
  await page.getByRole("tab", { name: "Paid online" }).click();
  await expect(page.getByRole("cell", { name: /159[.,]50|179[.,]50/ }).first()).toBeVisible();
  await page.screenshot({ path: "test-results/pay-staff.png", fullPage: true });
});
