import { chromium } from "playwright";
import { readFileSync, mkdirSync } from "node:fs";
import assert from "node:assert/strict";
const [user, password] = readFileSync("../.local/browser.txt", "utf8")
  .trim()
  .split(" ");
const browser = await chromium.launch({
  channel: "msedge",
  headless: true,
  args: [
    "--disable-gpu",
    "--disable-background-networking",
    "--disable-extensions",
    "--disable-component-update",
  ],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 970 } });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("response", (r) => {
  if (r.status() >= 400 && !(r.status() === 401 && r.url().endsWith("/api/me")))
    errors.push([r.status(), new URL(r.url()).pathname]);
});
page.setDefaultTimeout(30000);
page.setDefaultNavigationTimeout(90000);
const base = "http://127.0.0.1:5180";
const button = (name) => page.getByRole("button", { name, exact: true });
const title = (t) =>
  page.getByRole("heading", { name: t, exact: true }).waitFor();
mkdirSync("../.local/qa-screenshots", { recursive: true });
const shot = (name) =>
  page.screenshot({ path: "../.local/qa-screenshots/" + name + ".png" });
try {
  await page.goto(base);
  await page.getByRole("heading", { name: /Your health/ }).waitFor();
  await page.getByText("General Medicine", { exact: true }).waitFor();
  await page.locator(".lp-photo img").evaluate((img) => img.decode());
  await page.evaluate(() => document.fonts.ready);
  await shot("landing");
  const cleanCopy = async () =>
    assert.doesNotMatch(
      await page.locator("body").innerText(),
      /university|demo(?:nstration)?|fictional|simulation/i,
    );
  await cleanCopy();
  const directory = await page.evaluate(() =>
    fetch("/api/clinic").then((r) => r.json()),
  );
  if (directory.phone) {
    const dial = "tel:" + directory.phone.replace(/[^+0-9]/g, "");
    assert.equal(await page.locator(".lp-call").getAttribute("href"), dial);
    assert.equal(await page.locator(".lp-number").getAttribute("href"), dial);
  }
  await button("View all services & fees").click();
  assert.equal(
    await page.locator(".lp-prices strong").count(),
    directory.services.length,
  );
  await page.getByLabel("Search services").fill("ECG");
  await page.getByText("PKR 1,300", { exact: true }).waitFor();
  await button("Close").click();
  await button("All specialties").click();
  assert.equal(
    await page.locator(".lp-cards button").count(),
    directory.specialties.length,
  );
  await page.locator(".lp-cards button").first().click();
  await page.getByText(/Consultation fee/).waitFor();
  await button("Close").click();
  await button("Show fewer specialties").click();
  for (const width of [820, 320, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
    await page.waitForTimeout(260);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "landing at " + width,
    );
    if (width === 390) await shot("landing-mobile");
  }
  await button("Navigation menu").click();
  await page.getByRole("link", { name: "Contact", exact: true }).click();
  await page
    .locator("#contact")
    .getByRole("button", { name: "Talk in browser" })
    .click();
  await button("When do you open?").click();
  await page.getByRole("log").getByText(/9 am/).waitFor();
  await page.getByLabel("Clinic question").fill("What does an ECG cost?");
  await button("Send question").click();
  await page.getByRole("log").getByText(/1,300/).waitFor();
  await shot("reception-mobile");
  await button("Close").click();
  await page.setViewportSize({ width: 1440, height: 970 });
  await page.locator(".lp-staff").click();
  console.log("Landing page and guest reception passed");
  await title("Welcome back");
  await cleanCopy();
  await shot("signin");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(password);
  await button("Sign in").click();
  await title("Clinic overview");
  assert.equal(new URL(page.url()).pathname, "/dashboard");
  await cleanCopy();
  await page.waitForSelector(".recharts-surface");
  await page.getByRole("heading", { name: "Call performance" }).waitFor();
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download CSV" }).click();
  assert.match((await downloaded).suggestedFilename(), /^clinic-calls-/);
  await page.evaluate(() => document.fonts.ready);
  for (const [name, width, height] of [
    ["dashboard", 1440, 970],
    ["tablet", 820, 1180],
    ["mobile", 390, 844],
  ]) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(550);
    await shot(name);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      name,
    );
    console.log(name, "ok");
  }
  await button("Open menu").click();
  await page.getByRole("link", { name: "Appointments", exact: true }).click();
  await button("Calendar").click();
  await page.waitForSelector(".calgrid");
  await button("New appointment").click();
  await page
    .getByRole("dialog")
    .getByRole("combobox", { name: "Patient" })
    .selectOption({ index: 1 });
  await page
    .getByRole("dialog")
    .getByRole("combobox", { name: "Doctor" })
    .selectOption({ index: 1 });
  const date = new Date(Date.now() + 86400000 * 100);
  while (date.getUTCDay() !== 1) date.setUTCDate(date.getUTCDate() + 1);
  await page
    .getByLabel("Date", { exact: true })
    .fill(date.toISOString().slice(0, 10));
  await page.locator(".slots button").first().click();
  await button("Review appointment").click();
  await button("Confirm").click();
  await page.getByText("Appointment saved").waitFor();
  console.log("booking ok");
  await page.setViewportSize({ width: 1360, height: 920 });
  const go = async (name) => {
    await page.locator("nav").getByText(name, { exact: true }).click();
    await title(name);
  };
  await go("Patients");
  await button("Register patient").click();
  await page.getByLabel("Full name").fill("Sadia Yasin");
  await page
    .getByLabel("Mobile number")
    .fill("0300" + Math.floor(1000000 + Math.random() * 8900000));
  await page.getByLabel("Age in years").fill("29");
  await button("Save patient").click();
  await page.getByText("Patient saved").waitFor();
  await go("Doctors");
  await button("View profile").first().click();
  await button("Edit profile").click();
  await button("Save doctor").click();
  await page.getByText("Doctor saved").waitFor();
  await go("Voice console");
  await button("Start call").click();
  await page.getByLabel("Caller message").fill("How are you?");
  await button("Send").click();
  await page.getByText(/doing well/).waitFor();
  await page.getByLabel("Caller message").fill("How much does Dr Raza charge?");
  await button("Send").click();
  await page.getByText(/charges 3200/).waitFor();
  await page.getByText(/ML · consultation fees/).waitFor();
  await page
    .locator(".messages")
    .getByText(/Clinic reply/)
    .last()
    .waitFor();
  await button("End call").click();
  await button("New call").waitFor();
  await go("Call history");
  await button("Transcript").first().click();
  await page
    .getByRole("dialog")
    .getByText(/ML · consultation fees/)
    .waitFor();
  await button("Close").click();
  await go("ML laboratory");
  await title("Test a request");
  assert.equal(await page.locator(".matrix").count(), 0);
  assert.equal(await page.getByText("Training experiments").count(), 0);
  await button("Appointment demand").click();
  await title("Daily volume");
  await title("By department");
  assert.equal(await page.getByText("Model comparison").count(), 0);
  const demand = await page.evaluate(() =>
    fetch("/api/lab/demand").then((res) => res.json()),
  );
  assert.equal(demand.days.length, 7);
  await page
    .getByText(demand.report.selected + " trained on", { exact: false })
    .waitFor();
  await shot("weekly-demand");
  assert.equal(await page.locator(".day-row").count(), 7);
  await page.locator(".day-row").first().click();
  await button("All week").click();
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await page.waitForFunction(
      () => document.documentElement.scrollWidth <= innerWidth + 2,
    );
  }
  await page.setViewportSize({ width: 1440, height: 970 });
  await button("Intent classification").click();
  await title("Test a request");
  const report = await page.evaluate(() =>
    fetch("/api/lab").then((r) => r.json()),
  );
  await page
    .getByText(report.size.toLocaleString("en-US"), { exact: true })
    .waitFor();
  await button("Browse dataset").click();
  const dataset = page.getByRole("dialog");
  await dataset.getByText(new RegExp("of " + report.size + "$")).waitFor();
  await dataset.getByLabel("Dataset split").selectOption("test");
  await dataset.getByLabel("Errors only").check();
  const misses = report.results.test.n - report.results.test.correct;
  await dataset.getByText(new RegExp("of " + misses + "$")).waitFor();
  await shot("dataset");
  await dataset.getByLabel("Intent label").selectOption("emergency");
  await dataset.getByLabel("Errors only").uncheck();
  await dataset
    .getByText(new RegExp("of " + report.results.test.emergencies + "$"))
    .waitFor();
  await dataset.getByLabel("Search examples").fill("does-not-exist-12345");
  await dataset.getByText("No matching records").waitFor();
  await button("Close").click();
  await page.getByLabel("Caller request").fill("Book an appointment");
  await button("Predict").click();
  await page.locator(".summary").waitFor();
  await page.locator(".toast").waitFor({ state: "hidden" });
  await shot("lab");
  await button("Prediction history").click();
  const latest = page
    .locator("table")
    .filter({ hasText: "Human correction" })
    .locator("tbody tr")
    .first();
  await latest.getByLabel("Correct intent").selectOption("book_appointment");
  await latest.getByRole("button", { name: "Approve" }).click();
  await latest
    .getByText("Reviewed · book appointment", { exact: true })
    .waitFor();
  await button("Close").click();
  for (const name of ["Knowledge base", "Staff accounts", "Activity log"])
    await go(name);
  await go("Knowledge base");
  const contact = page
    .getByRole("row")
    .filter({ hasText: "What is your contact number?" });
  await contact.getByText("Edit").click();
  const publicPhone = page.locator('input[name="answer"]');
  await publicPhone.fill("+1 (202) 555-0123");
  assert(await publicPhone.evaluate((input) => input.checkValidity()));
  await button("Save faq").click();
  await contact.getByText("+1 (202) 555-0123").waitFor();
  const visitor = await browser.newPage({
    viewport: { width: 390, height: 844 },
  });
  await visitor.goto(base);
  await visitor.locator(".lp-call").waitFor();
  for (const selector of [".lp-call", ".lp-number", "footer a[href^='tel:']"]) {
    assert.equal(
      await visitor.locator(selector).getAttribute("href"),
      "tel:+12025550123",
    );
  }
  assert(
    await visitor.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await visitor.close();
  await contact.getByText("Edit").click();
  await publicPhone.fill(directory.phone);
  await button("Save faq").click();
  await contact.getByText(directory.phone).waitFor();
  console.log("Public phone links passed");
  await button("Account").click();
  await button("Sign out").click();
  await title("Welcome back");
  assert.deepEqual(errors, []);
  console.log("Staff workflows passed");
} catch (e) {
  await page.screenshot({ path: "../.local/browser-error.png" });
  console.log("Failed browser check", e.name, errors);
  throw e;
} finally {
  await browser.close();
}
