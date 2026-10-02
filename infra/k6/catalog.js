// Catalog load test (P4-T10, docs/10): 50 requests/s for 5 minutes against staging; p95 must stay under 500 ms
// (lists under 300 ms). Run: k6 run -e BASE_URL=https://staging.example infra/k6/catalog.js
// Staging only: the public API allows 120 requests/min per IP prefix, so run from an allowlisted load runner.

import http from 'k6/http';
import { check } from 'k6';

const BASE = `${__ENV.BASE_URL || 'http://127.0.0.1:8000'}/api/v1`;

export const options = {
  scenarios: {
    catalog: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.RPS || 50),
      timeUnit: '1s',
      duration: __ENV.DURATION || '5m',
      preAllocatedVUs: 50,
      maxVUs: 200,
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500'],
    'http_req_duration{kind:list}': ['p(95)<300'],
  },
};

export function setup() {
  const brands = http.get(`${BASE}/brands`).json('results') || [];
  const products = http.get(`${BASE}/products?limit=50`).json('results') || [];
  return { brands: brands.map((b) => b.slug), products: products.map((p) => p.slug) };
}

const pick = (items) => items[Math.floor(Math.random() * items.length)];

export default function (data) {
  const roll = Math.random();
  let response;
  if (roll < 0.15) {
    response = http.get(`${BASE}/home`, { tags: { kind: 'home' } });
  } else if (roll < 0.5 || !data.products.length) {
    response = http.get(`${BASE}/products?sort=newest`, { tags: { kind: 'list' } });
  } else if (roll < 0.65 && data.brands.length) {
    response = http.get(`${BASE}/brands/${pick(data.brands)}`, { tags: { kind: 'brand' } });
  } else {
    response = http.get(`${BASE}/products/${pick(data.products)}`, { tags: { kind: 'pdp' } });
  }
  check(response, { 'status 200': (r) => r.status === 200 });
}
