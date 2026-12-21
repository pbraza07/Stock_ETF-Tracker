'use strict';

const fs = require('node:fs');
const {stream, accessToken} = JSON.parse(fs.readFileSync(0, 'utf8'));
const response = {login: false, quoteAt: null, barAt: null};
if (typeof WebSocket !== 'function') {
  process.stdout.write(JSON.stringify({error: 'runtime'}));
  process.exit(0);
}

const url = new URL(stream.streamerSocketUrl);
const host = url.hostname;
if (url.protocol !== 'wss:' || url.username || url.password || url.port ||
    !['streamer-api.schwab.com', 'streamer-api.schwabapi.com'].includes(host)) {
  process.stdout.write(JSON.stringify(response));
  process.exit(0);
}

const socket = new WebSocket(url);
let finished = false;
const deadline = setTimeout(finish, 9500);

function finish() {
  if (finished) return;
  finished = true;
  clearTimeout(deadline);
  socket.close();
  process.stdout.write(JSON.stringify(response), () => process.exit(0));
}

function send(service, command, id, parameters) {
  socket.send(JSON.stringify({requests: [{
    service, command, requestid: String(id), parameters,
    SchwabClientCustomerId: stream.schwabClientCustomerId,
    SchwabClientCorrelId: stream.schwabClientCorrelId
  }]}));
}

socket.addEventListener('open', () => send('ADMIN', 'LOGIN', 0, {
  Authorization: accessToken, SchwabClientChannel: stream.schwabClientChannel,
  SchwabClientFunctionId: stream.schwabClientFunctionId
}));
socket.addEventListener('message', event => {
  let message;
  try { message = JSON.parse(event.data); } catch { return; }
  for (const reply of message.response || []) {
    if (String(reply.requestid) !== '0') continue;
    if (reply.content?.code !== 0) return finish();
    response.login = true;
    send('LEVELONE_EQUITIES', 'SUBS', 1, {keys: 'SPY', fields: '0,1,2,3,34,35'});
    send('CHART_EQUITY', 'SUBS', 2, {keys: 'SPY', fields: '0,1,2,3,4,5,6,7,8'});
  }
  for (const item of message.data || []) {
    for (const row of item.content || []) {
      if (row.key !== 'SPY') continue;
      if (item.service === 'LEVELONE_EQUITIES') recordTimestamp('quoteAt', row['34']);
      if (item.service === 'CHART_EQUITY' && Number.isFinite(row['5'])) recordTimestamp('barAt', row['7']);
    }
  }
  if (response.login && [response.quoteAt, response.barAt].every(stamp =>
    stamp !== null && Date.now() - stamp <= 180_000)) finish();
});
function recordTimestamp(field, stamp) {
  if (Number.isSafeInteger(stamp) && stamp > 0 && stamp <= Date.now() + 5000) {
    response[field] = Math.max(response[field] || 0, stamp);
  }
}
socket.addEventListener('error', finish);
socket.addEventListener('close', finish);
