# Recruitment dashboard

The React dashboard lets recruiters review applications, edit reply drafts, manage company knowledge, and build automation workflows. Applicants submit through the WordPress form.

## Screenshots

These screenshots show the demo workspace with sample applicant data.

### Job postings

Open roles and applicant counts in the recruiting workspace.

![Job postings in the recruitment dashboard](../docs/upwork-screenshots/01-job-postings.jpg)

### Candidate review

Application scores, CV evidence, and reply review alongside the candidate conversation.

![Candidate review in the recruitment dashboard](../docs/upwork-screenshots/02-ai-candidate-review.jpg)

### Automation workflow

A workflow with a review trigger, conditional branches, email, and posting actions.

![Automation workflow in the recruitment dashboard](../docs/upwork-screenshots/03-automation-workflow.jpg)

### Workflow conditions

The condition editor compares CV and message scores before choosing a branch.

![Workflow conditions in the recruitment dashboard](../docs/upwork-screenshots/04-workflow-conditions.jpg)

### Company knowledge

Company context, hiring guidance, and AI and sending controls.

![Company knowledge in the recruitment dashboard](../docs/upwork-screenshots/05-company-knowledge.jpg)

## Run locally

Set up and start the backend using the [root guide](../README.md), then run these commands from this directory:

```sh
npm ci
npm run dev
```

Open http://localhost:3000. The Vite development server proxies `/api` to `http://127.0.0.1:8000` and reads `WORDPRESS_API_KEY` from `../backend/.env`. Set the server environment variable `API_URL` to use another backend address. The proxy adds the key on the server; browser code does not need it.

## Commands

| Command | Purpose |
| --- | --- |
| `npm run build` | Build static assets in `dist/` |
| `npm run preview` | Preview the static build |
| `npm run check` | Check formatting and lint with Biome |
| `npm run generate-routes` | Regenerate the TanStack route tree |

The production build does not include the development API proxy. Hosting requires a server-side proxy and authentication.

## Source layout

Routes live in `src/routes/`, workflow and candidate-review components in `src/components/`, and API helpers in `src/lib/`. Shared UI components live in `src/components/ui/`. TanStack generates `src/routeTree.gen.ts`; edit route files rather than the generated tree.

The stack uses React 19, TypeScript, Vite, TanStack Router, Tailwind CSS 4, and shadcn/ui. See the [demo walkthrough](DEMO.md) for a manual review flow.
