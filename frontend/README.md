# GreenSpec frontend

React implementation of section 3.E of the GreenSpec plan.

## Run locally

From this directory:

```sh
npm ci
npm run dev
```

Open the Vite address printed in the terminal. Start the GreenSpec API separately. The frontend defaults to `http://localhost:8000`. To use a different address, copy `.env.example` to `.env.local`, set `VITE_API_URL`, and restart Vite. The API must allow the frontend's origin, typically `http://localhost:5173`.

## Workflow

Import a YAML spec or enter the project, budget, and use cases. Export the spec for CLI or CI use. **Evaluate spec** sends its JSON representation to the live `POST /evaluate` endpoint and displays the decisions, annual baseline comparison, and carbon budget status returned by the API. Download `routing.yaml` from a current report.

The UI keeps reports empty until evaluation succeeds. The optional chat drawer is outside this implementation.

Use `npm run build` to type-check and generate the production files in `dist/`.
