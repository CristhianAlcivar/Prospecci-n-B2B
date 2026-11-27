export const environment = {
  production: false,
  // Backend API base. `ng serve` (port 4200) talks to the backend on host
  // port 8000; the dockerized frontend goes through its own nginx, which
  // proxies /api to the backend — same origin, so it also works behind a
  // tunnel (ngrok) where the visitor's "localhost" is not this machine.
  apiUrl:
    typeof location !== 'undefined' && location.port === '4200'
      ? 'http://localhost:8000/api'
      : '/api',
};
