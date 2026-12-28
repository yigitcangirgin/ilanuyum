// How often and how long to wait for background jobs.

export const POLL_MS = 2000;
export const POLL_LIMIT = 30;

export const wait = (ms = POLL_MS) => new Promise((resolve) => setTimeout(resolve, ms));
