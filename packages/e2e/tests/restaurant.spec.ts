import { expect, test } from "@playwright/test";

import { accounts, MARKETPLACE_URL, signIn, signInOwner } from "./accounts";

// The restaurant journey (DECISIONS D116): the owner opens a restaurant, draws the ground floor and
// an upstairs with stairs and numbered tables; a traveller chooses a table on that drawing from
// the marketplace; the booking appears in the restaurant's book; a walk-in is seated on the floor.
test("draw a floor plan, reserve a table on it as a traveller, and run the floor", async ({ page, browser }) => {
  test.setTimeout(300_000);
  await signInOwner(page);
  await page.getByRole("link", { name: "Reservations" }).first().click();
  await page.getByRole("button", { name: "Set-up" }).click();
  await page.getByRole("button", { name: "Add a restaurant or venue" }).click();
  const outlet = page.getByRole("dialog", { name: "Add a restaurant or venue" });
  await outlet.getByLabel("Name").fill("The Courtyard");
  await outlet.getByLabel("Closes").fill("23:00");
  await outlet.getByLabel("Guests choose their own table").check();
  await outlet.getByLabel(/Show on the Diyneco marketplace/).check();
  await outlet.getByRole("button", { name: "Save" }).click();
  await expect(outlet).toBeHidden();

  // Ground floor: two new tables made on the drawing, moved with the keyboard, and stairs.
  await page.getByRole("button", { name: "Draw a floor plan" }).click();
  const draw = page.getByRole("dialog", { name: "Draw a floor plan" });
  for (const [label, seats] of [["1", "2"], ["2", "4"]] as const) {
    await draw.getByLabel("New table number").fill(label);
    await draw.getByLabel("Seats", { exact: true }).first().fill(seats);
    await draw.getByRole("button", { name: "Add table" }).click();
    await expect(draw.getByLabel("Table number", { exact: true })).toHaveValue(label);
  }
  const left = draw.getByLabel("Left");
  const before = Number(await left.inputValue());
  await draw.getByRole("button", { name: "2", exact: true }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(left).toHaveValue(String(before + 10));
  await draw.getByRole("button", { name: "+ Stairs" }).click();
  await left.fill("800");
  // Renumbering a table changes it everywhere.
  await draw.getByRole("button", { name: "2", exact: true }).focus();
  await page.keyboard.press("Enter");
  await draw.getByLabel("Table number", { exact: true }).fill("12");
  await draw.getByRole("button", { name: "Update table" }).click();
  await expect(draw.getByRole("button", { name: "12", exact: true })).toBeVisible();
  await draw.getByRole("button", { name: "Save plan" }).click();
  await expect(draw).toBeHidden();

  // Upstairs is a plan of its own.
  await page.getByRole("button", { name: "Draw a floor plan" }).click();
  await draw.getByLabel("Level").selectOption({ label: "Upstairs" });
  await draw.getByLabel("Name").fill("Loft");
  await draw.getByLabel("New table number").fill("21");
  await draw.getByRole("button", { name: "Add table" }).click();
  await expect(draw.getByLabel("Table number", { exact: true })).toHaveValue("21");
  await draw.getByRole("button", { name: "Save plan" }).click();
  await expect(draw).toBeHidden();
  await expect(page.getByRole("button", { name: "Edit Loft" })).toContainText("Upstairs");

  // The traveller finds the restaurant on the property's page and picks table 12 on the drawing.
  const visitor = await (await browser.newContext()).newPage();
  await visitor.goto(`${MARKETPLACE_URL}/account/sign-in`);
  await signIn(visitor, accounts.traveller.email, accounts.traveller.password);
  await expect(visitor.getByRole("heading", { name: "Lindiwe Traveller" })).toBeVisible();
  await visitor.goto(`${MARKETPLACE_URL}/stay/${accounts.slug}`);
  await visitor.getByRole("link", { name: "Reserve a table" }).click();
  await visitor.getByRole("button", { name: "19:00" }).click();
  await expect(visitor.getByRole("button", { name: /Loft · Upstairs/ })).toBeVisible();
  await visitor.getByRole("button", { name: /^12, / }).click();
  await expect(visitor.getByRole("combobox", { name: "Table", exact: true })).not.toHaveValue("");
  await visitor.getByRole("button", { name: /Reserve a table · 19:00/ }).click();
  await expect(visitor.getByRole("heading", { name: /Your table is reserved/ })).toBeVisible();
  const reference = (await visitor.locator("strong.font-mono").innerText()).trim();
  await visitor.getByRole("link", { name: "My bookings" }).last().click();
  await expect(visitor.getByText(reference)).toBeVisible();

  // It is in the restaurant's book for that day, at that table.
  await page.getByRole("button", { name: "Book", exact: true }).click();
  const tomorrow = new Date(Date.now() + 86_400_000);
  const day = `${tomorrow.getFullYear()}-${String(tomorrow.getMonth() + 1).padStart(2, "0")}-${String(tomorrow.getDate()).padStart(2, "0")}`;
  await page.getByLabel("Day").fill(day);
  const row = page.getByRole("row").filter({ hasText: reference });
  await expect(row).toContainText("Lindiwe Traveller");
  await expect(row.getByRole("cell").nth(3)).toHaveText("12");

  // On the live floor, a party of two walks in, sits at table 1, and leaves.
  await page.getByRole("button", { name: "Floor", exact: true }).click();
  await page.getByRole("button", { name: "Seat a walk-in" }).click();
  await page.getByRole("dialog", { name: "Seat a party now" }).getByRole("button", { name: "Seat now" }).click();
  await page.getByRole("button", { name: /^1, seated/ }).click();
  await page.getByRole("button", { name: "They have left" }).click();
  await expect(page.getByRole("button", { name: /^1, being cleared/ })).toBeVisible();
});
