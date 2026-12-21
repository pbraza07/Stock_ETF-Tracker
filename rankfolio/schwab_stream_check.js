'use strict';

const fs = require('node:fs');
const {stream, accessToken} = JSON.parse(fs.readFileSync(0, 'utf8'));
const response = {login: false, quotes: false, bars: false};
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
    if (item.service === 'LEVELONE_EQUITIES' && item.content?.some(quote => Number.isFinite(quote['3']))) response.quotes = true;
    if (item.service === 'CHART_EQUITY' && item.content?.some(bar => Number.isFinite(bar['5']))) response.bars = true;
  }
  if (response.login && response.quotes && response.bars) finish();
});
socket.addEventListener('error', finish);
socket.addEventListener('close', finish);
