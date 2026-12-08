# Revenue Cloud API Reference Viewer

Self-contained HTML viewer for the Revenue Cloud Business API reference documentation.

The reference content covers 155 endpoints across 9 API domains. Of these, 148 are grounded in the Release 264 (Winter '27, v68.0) developer guides: 143 in the Revenue Management guide and the five Context Service endpoints in the Industries Common guide (`docs/salesforce/264/dev-guide-industries/`). The remaining 7 are not fresh 264-guide extractions — six Billing entries are external Salesforce Commerce Payments APIs (under `/commerce/payments/`, outside the 264 Revenue Management Developer Guide), and one PCM endpoint (`/connect/pcm/products/{productId}/related-records`) is a legacy route with no 264 snapshot article — both retained for continuity. Treat a live 264 org as ground truth over the guide. The downloadable Postman collection JSON under the repository-root `postman/` folder follows the 264 (v68.0) guide and has been run against a live 264 org (todo 573; its README says what could not be confirmed there).

## Usage

Open `index.html` directly in any browser — no build step, no server required. Works offline and on GitHub Pages.

## What it contains

Content from the source markdown files in this directory (`docs/api/`). The viewer embeds all 155 endpoints, including the six v68 additions (Pricing Recipe Clone and Valid Elements, Unlock Transaction, Billing Checkout, Composite Collection Plan, Refund Credit Memo). Its data is hand-maintained, so when the two disagree the Markdown files are authoritative.

| Tab | Source file |
|-----|-------------|
| Overview | `../../postman/README.md` (repository root) |
| PCM | `pcm-business-apis-reference.md` |
| Product Discovery | `product-discovery-apis-reference.md` |
| Product Configurator | `product-configurator-apis-reference.md` |
| Pricing | `pricing-business-apis-v68.md` |
| Rate Management | `rate-management-apis-reference.md` |
| Transaction Management | `transaction-management-apis-reference.md` |
| Usage Management | `usage-management-apis-reference.md` |
| Billing | `billing-business-apis-reference.md` + `billing-apis-quick-reference.md` |
| Context Service | `context-service-apis-reference.md` |

## Features

- Full-text client-side search across all endpoints
- Dark/light theme toggle (default dark)
- Collapsible endpoint cards with request body field tables
- HTTP method badges (GET, POST, PUT, PATCH, DELETE)
- Sidebar navigation with per-domain section links

## Updating the viewer

There is no generator for `index.html`. It is hand-maintained: when a source markdown file in `docs/api/` changes, edit the matching endpoint card in `index.html` in the same change (as #476 and #477 did). The Markdown files stay authoritative when the two disagree. The file is fully self-contained — all content and styles are embedded inline.
