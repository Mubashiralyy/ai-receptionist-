import assert from "node:assert/strict";
import { chromium } from "playwright";

// Use synthetic Web Speech events, never the test machine's actual microphone.
const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  page.on("pageerror", (err) => errors.push(err.name));
  await page.addInitScript(() => {
    const test = (window.testVoice = {
      spoken: [],
      mic: null,
      speaking: false,
      starts: 0,
      echo: false,
    });
    class Recognition {
      start() {
        if (test.speaking || test.mic) test.echo = true;
        test.mic = this;
        test.starts++;
      }
      abort() {
        test.mic = null;
        this.onend?.();
      }
    }
    Object.defineProperty(window, "SpeechRecognition", { value: Recognition });
    Object.defineProperty(window, "speechSynthesis", {
      value: {
        cancel() {
          test.speaking = false;
        },
        speak(utterance) {
          if (test.mic) test.echo = true;
          test.spoken.push(utterance.text);
          test.speaking = true;
          queueMicrotask(() => {
            test.speaking = false;
            utterance.onend?.();
          });
        },
      },
    });
  });
  await page.goto("http://127.0.0.1:5180/");
  const btn = (name) => page.getByRole("button", { name, exact: true });
  await page
    .locator("#contact")
    .getByRole("button", { name: "Talk in browser" })
    .click();
  await btn("Start call").click();
  const listening = () => page.waitForFunction(() => !!window.testVoice.mic);
  await listening();
  await page.evaluate(() => {
    const v = window.testVoice;
    const m = v.mic;
    v.mic = null;
    m.onend();
  });
  await listening();
  assert.equal(await page.evaluate(() => window.testVoice.starts), 2);
  const say = async (text) => {
    await listening();
    await page.evaluate((text) => {
      const m = window.testVoice.mic;
      const result = Object.assign([{ transcript: text }], { isFinal: true });
      m.onresult({ results: [result] });
      m.onresult({ results: [result] });
      m.onend();
    }, text);
  };
  await say("I want to book an appointment");
  await listening();
  await page.getByText(/main reason for your visit/).waitFor();
  await say("I have a toothache Monday morning");
  await listening();
  await page.getByText(/Dentistry has openings/).waitFor();
  assert.equal(await page.evaluate(() => window.testVoice.spoken.length), 3);
  assert.equal(await page.evaluate(() => window.testVoice.echo), false);
  await btn("Pause mic").click();
  assert.equal(await page.evaluate(() => !!window.testVoice.mic), false);
  await btn("Resume mic").click();
  await listening();
  await page.evaluate(() =>
    window.testVoice.mic.onerror({ error: "not-allowed" }),
  );
  await page.getByRole("alert").waitFor();
  assert.equal(await page.evaluate(() => !!window.testVoice.mic), false);
  await btn("Resume mic").click();
  await say("first");
  await listening();
  await page.getByText(/patient's full name/).waitFor();
  await say("end call");
  await btn("New call").waitFor();
  assert.equal(await page.evaluate(() => !!window.testVoice.mic), false);
  assert(
    await page
      .locator(".lp-dialog")
      .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
  );
  await btn("New call").click();
  await listening();
  await btn("Close").click();
  assert.equal(await page.evaluate(() => !!window.testVoice.mic), false);
  assert.deepEqual(errors, []);
  console.log(
    "Synthetic hands-free browser call passed, including duplicate events, turn-taking, pause, permissions and hangup.",
  );
} finally {
  await browser.close();
}
