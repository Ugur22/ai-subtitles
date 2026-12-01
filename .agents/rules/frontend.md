---
trigger: glob
globs:
  - "frontend/src/**/*.ts"
  - "frontend/src/**/*.tsx"
  - "frontend/src/**/*.css"
description: Frontend React, Vite, TypeScript, React Query, polling cost, styling, and Vitest verification rules.
---

# Frontend rules

## Stack
React 19, Vite 6, TypeScript 5.7, Tailwind 3, TanStack Query 5, axios, react-router 7, ESLint 9, Vitest 3.

## Layout (`frontend/src`)
- `components/features/<domain>/` holds feature UI (chat, transcription, speakers, jobs, search, face-tagging); shared pieces are in `components/{common,layout,pages}`, and auth, admin and settings have their own folders.
- `hooks/use*.ts(x)` hold data and behavior; `services/api.ts` and `services/auth.ts` make the backend calls; `contexts/`, `types/`, `utils/` and `lib/` hold the rest. Query keys live in `lib/queryKeys.ts`.
- `services/api.ts`, `config.ts` and `App.tsx` are core modules: touching them makes the change Review tier.

## Rules
- Base URLs: `config.ts` exports `API_BASE_URL` and `getApiUrl`; use them and never hardcode a base URL.
- Server data goes through React Query.
- Never poll fast or forever. `/api/*` is proxied through Netlify to Cloud Run, so a tight polling loop drives backend cost; poll only while work is active, back off, and stop on completion and on error. The `polling` ratchet (`tools/ratchets/rules/`) enforces this.
- Keep types strict: no `any` to get past `tsc`. Shared job types are in `types/job.ts`.
- Match the neighbouring component before inventing a pattern, and style with Tailwind utility classes.
- Lint, TypeScript, Vite and Vitest configs and `package.json` are guard paths.

## Verification
- Vitest runs `*.test.ts` files next to the code they test (see `components/features/chat/*.test.ts`). Test hooks with `renderHook` and components with `@testing-library/react` (jsdom; add `// @vitest-environment jsdom` as the existing hook tests do). Prefer a plain function when the logic allows. Never test frontend behaviour by reading `.tsx` source from Python.
- `make check` runs ESLint, `tsc` and Vitest. Say plainly when a visual change was not viewed in a browser.
