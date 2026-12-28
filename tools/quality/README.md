# Local browser smoke check
Start an isolated local VÉLØ app on 127.0.0.1:8000 with test configuration.
Install with `npm install --prefix tools/quality`, then
`npx --prefix tools/quality playwright install chromium` and
`npm test --prefix tools/quality`. This checks dashboard availability only.
The browser blocks non-GET/HEAD and non-local requests. Never use a production
server for this test. The app itself must use test credentials and isolated data.
