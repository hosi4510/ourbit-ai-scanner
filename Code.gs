/**
 * OURBIT AI Scanner - foundation
 * Alert-only. Never places or modifies orders.
 *
 * Apps Script > Project Settings > Script Properties:
 * TELEGRAM_BOT_TOKEN = your bot token
 * TELEGRAM_CHAT_ID = 605619534
 */
const CONFIG = {
  BASE_URL: 'https://futures.ourbit.com',
  TELEGRAM_CHAT_ID: '605619534',
  TICKER_PATH: '/api/v1/contract/ticker',
  DRY_RUN: true
};

function testOurbitConnection() {
  const response = UrlFetchApp.fetch(CONFIG.BASE_URL + CONFIG.TICKER_PATH, {
    method: 'get',
    muteHttpExceptions: true
  });
  const code = response.getResponseCode();
  if (code < 200 || code >= 300) {
    throw new Error('OURBIT HTTP ' + code + ': ' + response.getContentText().slice(0, 500));
  }
  const body = JSON.parse(response.getContentText());
  Logger.log('OURBIT ticker response received. Top-level type: ' + typeof body);
  Logger.log('Preview: ' + response.getContentText().slice(0, 1500));
  return 'OURBIT connection OK';
}

function testTelegramConnection() {
  const props = PropertiesService.getScriptProperties();
  const token = props.getProperty('TELEGRAM_BOT_TOKEN');
  const chatId = props.getProperty('TELEGRAM_CHAT_ID') || CONFIG.TELEGRAM_CHAT_ID;
  if (!token) throw new Error('Set TELEGRAM_BOT_TOKEN in Script Properties first.');
  const url = 'https://api.telegram.org/bot' + token + '/sendMessage';
  const response = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      chat_id: chatId,
      text: 'اتصال آزمایشی اسکنر OURBIT به تلگرام موفق بود. هنوز هیچ معامله‌ای اجرا نمی‌شود.'
    }),
    muteHttpExceptions: true
  });
  const code = response.getResponseCode();
  if (code < 200 || code >= 300) {
    throw new Error('Telegram HTTP ' + code + ': ' + response.getContentText().slice(0, 500));
  }
  return 'Telegram connection OK';
}

function sendTelegramAlert(message) {
  const props = PropertiesService.getScriptProperties();
  const token = props.getProperty('TELEGRAM_BOT_TOKEN');
  const chatId = props.getProperty('TELEGRAM_CHAT_ID') || CONFIG.TELEGRAM_CHAT_ID;
  if (!token) throw new Error('Missing TELEGRAM_BOT_TOKEN in Script Properties.');
  const response = UrlFetchApp.fetch('https://api.telegram.org/bot' + token + '/sendMessage', {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({ chat_id: chatId, text: message }),
    muteHttpExceptions: true
  });
  if (response.getResponseCode() < 200 || response.getResponseCode() >= 300) {
    throw new Error('Telegram HTTP ' + response.getResponseCode() + ': ' + response.getContentText());
  }
}
