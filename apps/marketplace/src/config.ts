export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3007").replace(/\/$/, "");
export const MERCHANT_URL = (process.env.NEXT_PUBLIC_MERCHANT_URL ?? "http://localhost:3001").replace(/\/$/, "");
