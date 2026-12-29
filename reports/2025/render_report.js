async page => {
  const root = '/Users/lizenghui/Documents/fitness/reports/2025/';
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('http://127.0.0.1:5051/');
  await page.waitForFunction(() => window.reportReady === true);
  await page.evaluate(() => document.fonts.ready);
  const baseline = await page.evaluate(() => ({
    calendarDays: document.querySelectorAll('#heatmap .active-cell').length,
    monthlyTotal: D.months.reduce((n, m) => n + m.sessions, 0),
    recordedSets: D.recorded_sets,
    entries: D.entry_count,
    insights: D.insights.length,
    insightCards: document.querySelectorAll('#insight-grid .insight-card').length,
  }));
  if (baseline.calendarDays !== 90 || baseline.monthlyTotal !== 90 ||
      baseline.recordedSets !== 1889 || baseline.entries !== 659 ||
      baseline.insights !== 8 || baseline.insightCards !== 8) {
    throw new Error('Report values do not match the verified database totals');
  }
  await page.locator('[data-month="2"]').click();
  if ((await page.locator('#detail-title').textContent()) !== '2 月 · 6 节课 / 44 条动作记录') {
    throw new Error('Month selection failed');
  }
  await page.locator('.lesson-card summary').first().click();
  if (!(await page.locator('.lesson-card').first().getAttribute('open') === '')) {
    throw new Error('Lesson expansion failed');
  }
  for (const [lift, expected] of [['trap', '110'], ['squat', '100'], ['bench', '80']]) {
    await page.locator(`[data-lift="${lift}"]`).click();
    if ((await page.locator('#chart-peak').textContent()) !== expected) {
      throw new Error(`Weight chart selection failed: ${lift}`);
    }
  }
  await page.locator('[data-month="12"]').click();
  const layouts = [];
  for (const width of [1440, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 950 });
    const layout = await page.evaluate(() => ({
      width: innerWidth, scrollWidth: document.documentElement.scrollWidth,
      overflow: document.documentElement.scrollWidth > innerWidth,
    }));
    if (layout.overflow) throw new Error(`Horizontal overflow at ${width}px`);
    layouts.push(layout);
    if (width === 1440 || width === 390) {
      await page.screenshot({ path: root + (width === 1440 ? '.desktop-preview.png' : '.mobile-preview.png'),
                              fullPage: true, animations: 'disabled' });
    }
  }
  await page.goto('http://127.0.0.1:5051/?poster');
  await page.setViewportSize({ width: 1080, height: 2440 });
  await page.waitForFunction(() => window.reportReady === true);
  await page.evaluate(() => document.fonts.ready);
  const poster = await page.evaluate(() => ({
    closingBottom: document.querySelector('.p-close').getBoundingClientRect().bottom,
    footerTop: document.querySelector('.p-foot').getBoundingClientRect().top,
    width: document.querySelector('.poster').getBoundingClientRect().width,
    height: document.querySelector('.poster').getBoundingClientRect().height,
  }));
  if (poster.closingBottom + 20 > poster.footerTop) throw new Error('Poster footer overlaps the closing line');
  await page.locator('.poster').screenshot({ path: root + 'fitness-2025.png', animations: 'disabled', scale: 'css' });
  await page.pdf({ path: root + 'fitness-2025.pdf', printBackground: true, preferCSSPageSize: true,
                   displayHeaderFooter: false });
  const insights = await page.evaluate(() => D.insights.map(({slug,title}) => ({slug,title})));
  const insightLayouts = [];
  for (const [index, insight] of insights.entries()) {
    await page.goto('http://127.0.0.1:5051/insights.html?card=' + insight.slug);
    await page.setViewportSize({ width: 1296, height: 698 });
    await page.waitForFunction(() => window.reportReady === true);
    await page.evaluate(() => document.fonts.ready);
    const layout = await page.evaluate(() => {
      const story = document.querySelector('.story.selected');
      return { title: story.querySelector('h1').textContent, width: story.getBoundingClientRect().width,
               height: story.getBoundingClientRect().height, scrollWidth: story.scrollWidth,
               copyBottom: story.querySelector('.story-copy').getBoundingClientRect().bottom,
               footerTop: story.querySelector('.story-footer').getBoundingClientRect().top };
    });
    if (layout.scrollWidth > 1296 || layout.copyBottom + 20 > layout.footerTop) {
      throw new Error('Insight card text overlaps: ' + insight.slug);
    }
    insightLayouts.push(layout);
    await page.locator('.story.selected').screenshot({
      path: root + 'insights/' + String(index + 1).padStart(2, '0') + '-' + insight.slug + '.png',
      animations: 'disabled', scale: 'css',
    });
  }
  await page.goto('http://127.0.0.1:5051/insights.html');
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.waitForFunction(() => window.reportReady === true);
  await page.pdf({ path: root + 'fitness-2025-insights.pdf', printBackground: true,
                   preferCSSPageSize: true, displayHeaderFooter: false });
  if (errors.length) throw new Error(errors.join('; '));
  await page.goto('http://127.0.0.1:5051/');
  await page.setViewportSize({ width: 1440, height: 1000 });
  return { baseline, layouts, poster, insightLayouts, pageErrors: errors,
           exports: ['fitness-2025.png', 'fitness-2025.pdf', 'fitness-2025-insights.pdf', 'insights/*.png'] };
}
