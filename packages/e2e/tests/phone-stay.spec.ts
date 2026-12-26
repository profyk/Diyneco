import { expect, test } from "@playwright/test";

import { accounts, GUEST_URL, MARKETPLACE_URL, MERCHANT_URL, signIn, signInOwner } from "./accounts";

// The guest's phone beside the room tablet (D118): join with the tablet's code, order on the
// phone, see it on the tablet, and ask to check out.
test("a phone and the room tablet show the same stay", async ({ page, browser }) => {
  test.setTimeout(900_000);
  await signInOwner(page);
  await page.goto(`${MERCHANT_URL}/devices`);
  await page.getByRole("button", { name: "Set up a device" }).click();
  const setup = page.getByRole("dialog", { name: "Set up a device" });
  await setup.getByLabel("Device").selectOption({ label: "Room tablet" });
  await setup.getByLabel("Room").selectOption({ label: accounts.room });
  await setup.getByRole("button", { name: "Create setup code" }).click();
  const code = (await setup.getByText("Setup code", { exact: true }).locator("xpath=following-sibling::p[1]").innerText()).replace(/\s/g, "");

  const tablet = await (await browser.newContext({ viewport: { width: 1280, height: 800 } })).newPage();
  await tablet.goto(GUEST_URL);
  await tablet.waitForLoadState("networkidle");
  await tablet.getByLabel("Hotel ID").fill(accounts.hotel_code);
  await tablet.getByLabel("Setup code").fill(code);
  await tablet.getByLabel("Manager PIN", { exact: true }).fill(accounts.pin);
  await tablet.getByRole("button", { name: "Set up tablet" }).click();
  await expect(tablet.getByText(`Room ${accounts.room}`)).toBeVisible({ timeout: 240_000 }); // pairing hashes a PIN: slow on a small machine

  // A walk-in checks in, unless an earlier run left the room occupied.
  await page.goto(`${MERCHANT_URL}/stays`);
  await page.getByRole("button", { name: "Walk-in check-in" }).click();
  const walkIn = page.getByRole("dialog", { name: "Walk-in check-in" });
  const room = walkIn.getByLabel("Room").locator("option", { hasText: new RegExp(`^${accounts.room}\\b`) });
  await expect(walkIn.getByLabel("Room").locator("option").nth(1)).toBeAttached();
  if (await room.count()) {
    await walkIn.getByLabel("Room").selectOption((await room.first().getAttribute("value"))!);
    await walkIn.getByLabel("Guest name").fill("Lindiwe Traveller");
    await walkIn.getByRole("button", { name: "Check in" }).click();
    await expect(walkIn).toBeHidden();
  }

  await tablet.getByRole("button", { name: "Use your phone" }).click();
  const link = tablet.getByRole("dialog", { name: "Use your phone" });
  await expect(link.getByAltText(/QR code/)).toBeVisible();
  const phoneCode = (await link.locator("p.font-mono").innerText()).trim();
  await tablet.screenshot({ path: "test-results/tablet-code.png" });

  const phone = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await phone.goto(`${MARKETPLACE_URL}/my-stay#code=${encodeURIComponent(phoneCode)}`);
  await phone.waitForURL(/sign-in/);
  await signIn(phone, accounts.traveller.email, accounts.traveller.password);
  await expect(phone.getByLabel(/Code from the room tablet/)).toHaveValue(phoneCode);
  await phone.getByRole("button", { name: "Join the stay" }).click();
  await expect(phone.getByText(new RegExp(`Room ${accounts.room}`))).toBeVisible();
  // The first name only; the list item also holds the Remove button.
  await expect(link.getByRole("listitem").filter({ hasText: /^\s*Lindiwe\s*Remove\s*$/ })).toBeVisible();
  await link.getByRole("button", { name: "Done" }).click();

  await expect(phone.getByText(/10% service for the staff is added/)).toBeVisible();
  await phone.screenshot({ path: "test-results/phone-menu.png" });
  await phone.getByRole("button", { name: /Garden Burger/ }).click();
  await phone.getByRole("button", { name: "Add", exact: true }).click();
  await phone.getByRole("button", { name: /Review order/ }).click();
  await phone.getByRole("dialog", { name: "Your order" }).getByRole("button", { name: /Place order/ }).click();
  await expect(phone.getByText("Your order is in.")).toBeVisible();

  // The same order and bill on the tablet.
  await tablet.getByRole("button", { name: "My orders" }).click();
  await expect(tablet.getByText("Ordered from a phone").first()).toBeVisible();
  await tablet.screenshot({ path: "test-results/tablet-orders.png" });

  await phone.getByRole("button", { name: "Bill" }).click();
  await expect(phone.getByText("Leave a tip of your choice")).toBeVisible();
  await phone.screenshot({ path: "test-results/phone-bill.png", fullPage: true });
  const leaving = phone.getByRole("button", { name: /I'm leaving/ });
  if (await leaving.isVisible()) await leaving.click();
  await expect(phone.getByText(/Reception knows you are leaving/)).toBeVisible();
  await page.goto(`${MERCHANT_URL}/stays`);
  await page.getByRole("tab", { name: "In house" }).click();
  await expect(page.getByText("Wants to check out").first()).toBeVisible();
});
