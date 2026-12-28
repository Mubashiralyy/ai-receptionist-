import assert from "node:assert/strict";
import { chromium } from "playwright";

// Use synthetic Web Speech events, never the test machine's actual microphone.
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
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultNavigationTimeout(90000);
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
    const realNow = Date.now;
    test.offset = 0;
    Date.now = () => realNow() + test.offset;
    class Recognition {
      start() {
        if (test.speaking || test.mic) test.echo = true;
        test.mic = this;
        test.starts++;
        this.onstart?.();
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
          if (test.hold) return;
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
    v.offset = 80000;
    const m = v.mic;
    v.mic = null;
    m.onend();
  });
  await listening();
  assert.equal(await page.evaluate(() => window.testVoice.starts), 2);
  await page.evaluate(() => window.testVoice.mic.onerror({ error: "network" }));
  await listening();
  assert.equal(await page.evaluate(() => window.testVoice.starts), 3);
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
  await page.evaluate(() => (window.testVoice.hold = true));
  await say("first");
  await btn("Speak now").click();
  await page.evaluate(() => (window.testVoice.hold = false));
  await listening();
  await page.getByText(/patient's name/).waitFor();
  await say("just movies");
  await listening();
  assert.match(
    await page.evaluate(() => window.testVoice.spoken.at(-1)),
    /name/i,
  );
  await say("Ali");
  await listening();
  await say("45");
  await listening();
  await say("It's zero three before four five");
  await listening();
  assert.match(
    await page.evaluate(() => window.testVoice.spoken.at(-1)),
    /0 3 4 5/,
  );
  await say("Where is the clinic?");
  await listening();
  await say("1123456");
  await listening();
  await say("26");
  await listening();
  assert.match(
    await page.evaluate(() => window.testVoice.spoken.slice(-2).join(" ")),
    /Ali, age 26.*0 3 4 5, 1 1 2, 3 4 5 6/,
  );
  assert.notEqual(
    await page.evaluate(() => window.testVoice.spoken.at(-1)),
    "change.",
  );
  await say("end call");
  await btn("New call").waitFor();
  assert.equal(await page.evaluate(() => !!window.testVoice.mic), false);
  assert(
    await page
      .locator(".lp-dialog")
      .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
  );
  await page.getByLabel(/Interrupt by voice/).check();
  await btn("New call").click();
  await listening();
  await say("I need a dental appointment on Monday");
  await listening();
  await say("first");
  await listening();
  await page.evaluate(() => (window.testVoice.hold = true));
  await say("Jordan Example");
  await page.waitForFunction(
    () => window.testVoice.speaking && !!window.testVoice.mic,
  );
  await page.evaluate(() => {
    const v = window.testVoice;
    const m = v.mic;
    const result = (transcript, isFinal = true) =>
      m.onresult({ results: [Object.assign([{ transcript }], { isFinal })] });
    result(v.spoken.at(-1));
    result("yes");
    if (!v.speaking) throw new Error("Playback echo or consent was accepted");
    result("Where is the clinic", false);
    if (v.speaking)
      throw new Error("Interim speech failed to interrupt playback");
    v.hold = false;
    result("Where is the clinic");
    result("Where is the clinic");
  });
  await listening();
  await page
    .getByText(/Crescent Lane/)
    .first()
    .waitFor();
  await say("Okay let's book my appointment again");
  await listening();
  await page.getByText(/Jordan Example.*mobile number/).waitFor();
  await say("end call");
  await btn("New call").waitFor();
  await page.getByLabel(/Interrupt by voice/).uncheck();
  await btn("New call").click();
  await listening();
  // Clock jumps exercise idle recovery across more than one hour of simulated conversation.
  for (const phrase of [
    "where is the clinic",
    "how are you",
    "what are your opening hours",
    "I need an appointment",
  ]) {
    await page.evaluate(() => {
      window.testVoice.offset += 20 * 60000;
    });
    await say(phrase);
    await listening();
  }
  await page.waitForFunction(() =>
    document.querySelector(".bc-clock")?.textContent.startsWith("80:"),
  );
  await page.getByLabel("Speech language").selectOption("ur-PK");
  await say("دانت میں درد ہے پیر صبح");
  await listening();
  assert.equal(await page.evaluate(() => window.testVoice.mic.lang), "ur-PK");
  await page.getByText(/دستیاب/).waitFor();
  await page.evaluate(() => {
    window.testVoice.offset += 28 * 60000 + 5000;
  });
  await page.getByText(/Idle call ends/).waitFor();
  await say("پہلا");
  await listening();
  await page.getByText(/مریض کا نام/).waitFor();
  assert.equal(await page.getByText(/Idle call ends/).count(), 0);
  await btn("Close").click();
  assert.equal(await page.evaluate(() => !!window.testVoice.mic), false);
  assert.deepEqual(errors, []);
  console.log(
    "Synthetic hands-free browser call passed, including duplicate events, turn-taking, pause, permissions and hangup.",
  );
} finally {
  await browser.close();
}
