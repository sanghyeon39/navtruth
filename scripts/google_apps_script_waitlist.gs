/**
 * NAVTruth.com - Early Bird $9 Waitlist Receiver (Google Apps Script)
 *
 * Columns logged automatically:
 * [Submitted At (UTC), Email, Viewing Ticker, Page URL, Holdings]
 */

const SHEET_NAME = "Waitlist";
const HEADERS = ["Submitted At (UTC)", "Email", "Viewing Ticker", "Page URL", "Holdings"];

function getOrInitSheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = ss.getSheetByName(SHEET_NAME);
  if (!sheet) {
    sheet = ss.getSheets()[0];
    sheet.setName(SHEET_NAME);
  }
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(HEADERS);
    sheet.getRange(1, 1, 1, HEADERS.length).setFontWeight("bold");
    sheet.setFrozenRows(1);
  }
  return sheet;
}

function jsonResponse_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function doGet() {
  return jsonResponse_({
    ok: true,
    service: "NAVTruth Waitlist",
    timestampUtc: new Date().toISOString()
  });
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const raw = (e && e.postData && e.postData.contents) ? e.postData.contents : "{}";
    const data = JSON.parse(raw);
    const email = String(data.email || "").trim();

    if (!email || email.indexOf("@") === -1) {
      return jsonResponse_({ ok: false, error: "Invalid email" });
    }

    const submittedAt = String(data.submittedAt || new Date().toISOString());
    const ticker = String(data.ticker || "").trim();
    const pageUrl = String(data.pageUrl || data.source || "").trim();
    const holdings = String(data.holdings || "unspecified").trim();

    const sheet = getOrInitSheet_();
    sheet.appendRow([submittedAt, email, ticker, pageUrl, holdings]);

    return jsonResponse_({ ok: true, email: email });
  } catch (err) {
    return jsonResponse_({ ok: false, error: String(err) });
  } finally {
    lock.releaseLock();
  }
}
