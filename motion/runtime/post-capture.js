// Draws one public post through its platform's own public embed in a headless browser and saves a picture of just the
// post (bridge\letitedit\pictures\posts.py runs it). Nothing is signed in: the browser runs on a new, empty profile.
// usage: node post-capture.js <browser exe> <job.json>
// job: {page: html file to open, out: png path, width: viewport width, scale: device pixel ratio,
//       selector: the element cropped to (an embed's frame, or a card on the page itself), in_frame: the post is drawn
//       inside that frame (an embed) or on the page (a card), find: {text, date, avatar, more, name, handle}: where the
//       post's parts are (CSS selectors), has_buttons: the post has a button row under its date (an embed), hide: parts
//       left out ('buttons', 'avatar', 'date'), timeout_s}
// One JSON line on stdout: {ok, width, height, trimmed, hidden, words: [[word, x0, y0, x1, y1], ...],
// parts: {avatar, name, handle, date: [x0, y0, x1, y1]}, frame_text} (boxes in CSS pixels from the picture's top left)
// or {ok: false, error}.
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
// LETITEDIT_MOTION_ENGINE: another install's engine folder (a checkout without its own)
const engine = process.env.LETITEDIT_MOTION_ENGINE || path.join(__dirname, '..', 'engine');
const puppeteer = require(path.join(engine, 'node_modules', 'puppeteer-core'));

const browserPath = process.argv[2];
let jobText = fs.readFileSync(process.argv[3], 'utf8');
if (jobText.charCodeAt(0) === 0xFEFF) jobText = jobText.slice(1);
const job = JSON.parse(jobText);
const sleep = ms => new Promise(r => setTimeout(r, ms));

// Runs where the post is drawn (the embed's own frame, or the page): leaves out the parts asked, then measures every
// word of the post's text and where the post ends (the date line, or the text when the date is left out).
// Coordinates are that document's CSS pixels.
function partsInFrame(hide, find) {
  const q = s => (s ? document.querySelector(s) : null);
  const text = q(find.text);
  if (!text) return null;
  // the row an element sits in: its ancestor that is a sibling of the text's own branch
  const rowOf = el => {
    let n = el;
    while (n.parentElement && !n.parentElement.contains(text)) n = n.parentElement;
    return n;
  };
  const gone = el => el && el.style.setProperty('display', 'none', 'important');
  const hidden = [];
  const avatar = q(find.avatar);
  if (hide.includes('avatar') && avatar) { gone(avatar.closest('a') || avatar); hidden.push('avatar'); }
  const time = q(find.date);
  const dateRow = time ? rowOf(time) : null;
  if (hide.includes('date') && dateRow) { gone(dateRow); hidden.push('date'); }
  const last = (dateRow && !hidden.includes('date')) ? dateRow : text;
  const words = [];
  const more = q(find.more);
  const walker = document.createTreeWalker(text, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (more && more.contains(n)) continue;
    const re = /\S+/g;
    let m;
    while ((m = re.exec(n.data))) {
      const r = document.createRange();
      r.setStart(n, m.index);
      r.setEnd(n, m.index + m[0].length);
      const rects = [...r.getClientRects()].filter(q => q.width > 0 && q.height > 0);
      if (!rects.length) continue;
      words.push([m[0], Math.min(...rects.map(q => q.left)), Math.min(...rects.map(q => q.top)),
        Math.max(...rects.map(q => q.right)), Math.max(...rects.map(q => q.bottom))]);
    }
  }
  // where the post's own parts are, for pointing at or blurring one: avatar, name, handle, date
  const parts = {};
  const box = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 ? [r.left, r.top, r.right, r.bottom] : null; };
  if (avatar && !hidden.includes('avatar')) parts.avatar = box(avatar);
  if (q(find.name)) parts.name = box(q(find.name));
  if (q(find.handle)) parts.handle = box(q(find.handle));
  for (const a of (find.name ? [] : document.querySelectorAll('a'))) {
    const t = (a.innerText || '').trim();
    if (!parts.handle && /^@\w{1,15}$/.test(t)) parts.handle = box(a);
    // the author's name: the first link with words in it above the post's text (not the handle, not Follow)
    if (!parts.name && t && !t.startsWith('@') && t !== 'Follow'
        && (a.compareDocumentPosition(text) & Node.DOCUMENT_POSITION_FOLLOWING)) parts.name = box(a);
  }
  if (time && !hidden.includes('date')) parts.date = box(time);
  return { words, bottom: last.getBoundingClientRect().bottom, hidden, parts, frameText: text.innerText };
}

(async () => {
  let browser = null;
  const deadline = Date.now() + (job.timeout_s || 40) * 1000;
  const hide = job.hide || [];
  const find = job.find || {};
  try {
    browser = await puppeteer.launch({
      executablePath: browserPath, headless: /headless-shell/i.test(browserPath) ? 'shell' : true,
      args: ['--disable-extensions', '--no-first-run', '--disable-features=Translate', '--edge-skip-compat-layer-relaunch',
        '--mute-audio', '--hide-scrollbars'],
    });
    const page = await browser.newPage();
    await page.setViewport({ width: job.width || 700, height: 1600, deviceScaleFactor: job.scale || 2 });
    await page.goto(pathToFileURL(job.page).href, { waitUntil: 'load', timeout: 30000 });
    // The embed script swaps the quoted post for its own frame and then fills it: wait for the frame, then for its
    // height to stop changing and its pictures to finish loading.
    let el = null;
    while (Date.now() < deadline) {
      el = await page.$(job.selector);
      if (el) break;
      await sleep(250);
    }
    if (!el) throw new Error('the post did not draw (the platform did not answer, or the post is gone or not public)');
    let last = -1, steady = 0;
    while (Date.now() < deadline && steady < 6) {
      const box = await el.boundingBox();
      const h = box ? Math.round(box.height) : 0;
      steady = (h > 40 && h === last) ? steady + 1 : 0;
      last = h;
      await sleep(250);
    }
    let post = null;
    for (const f of page.frames()) {   // every picture loaded: the embed's and a card's own
      try {
        await f.evaluate(() => Promise.all([...document.images].map(i => i.complete ? 0
          : new Promise(r => { i.onload = i.onerror = r; setTimeout(r, 8000); }))));
        await f.evaluate(() => document.fonts.ready.then(() => true));
      } catch (e) { /* a frame that went away */ }
    }
    try { await page.waitForNetworkIdle({ idleTime: 500, timeout: Math.max(1000, deadline - Date.now()) }); } catch (e) { /* busy */ }
    const drawn = () => (job.in_frame ? page.frames().filter(f => f !== page.mainFrame()) : [page.mainFrame()]);
    for (const f of drawn()) {
      try { post = await f.evaluate(partsInFrame, hide, find); } catch (e) { post = null; }
      if (post) break;
    }
    if (!post) throw new Error('the post drew without its text (the platform drew something else)');
    await sleep(300);   // a part left out moves what follows it: let the frame lay out again
    for (const f of drawn()) {
      try { const again = await f.evaluate(partsInFrame, hide, find); if (again) { post = again; break; } } catch (e) { /* gone */ }
    }
    const box = await el.boundingBox();
    if (!box || box.height < 40) throw new Error('the post drew as an empty box');
    if (!job.in_frame) {   // a card on the page: its own coordinates are the page's, the picture starts at the card
      const at = b => b && [b[0] - box.x, b[1] - box.y, b[2] - box.x, b[3] - box.y];
      post.words = post.words.map(w => [w[0], ...at(w.slice(1))]);
      for (const k of Object.keys(post.parts)) post.parts[k] = at(post.parts[k]);
      post.bottom -= box.y;
    }
    // 'buttons': the post ends under its date line (or its text); the like, reply and share row is left out and the
    // caller (posts.py) draws the card's bottom edge again.
    const clip = { x: box.x, y: box.y, width: box.width, height: box.height };
    let trimmed = false;
    if (job.has_buttons && hide.includes('buttons') && post.bottom > 40 && post.bottom < box.height) {
      clip.height = Math.ceil(post.bottom + (job.trim_pad || 12));
      trimmed = true;
    }
    fs.mkdirSync(path.dirname(job.out), { recursive: true });
    // captureBeyondViewport would resize the page for the picture and the embed would lay itself out again
    await page.screenshot({ path: job.out, type: 'png', omitBackground: true, clip, captureBeyondViewport: false });
    console.log(JSON.stringify({ ok: true, width: Math.round(clip.width), height: Math.round(clip.height), trimmed,
      hidden: post.hidden.concat(trimmed ? ['buttons'] : []), words: post.words, parts: post.parts, frame_text: post.frameText }));
  } catch (e) {
    console.log(JSON.stringify({ ok: false, error: String((e && e.message) || e) }));
  } finally {
    try { if (browser) await browser.close(); } catch (e) { /* gone */ }
  }
})();
