# AI Vehicle Maintenance Assistant

An AI assistant for car owners. Ask it questions in plain English:

- *"How much oil does my car take?"* → it answers from **your car's owner's manual**, with the page number.
- *"What maintenance is due at 60,000 miles?"* → it checks the **official maintenance schedule**.
- *"How much have I spent on my car this year?"* → it adds up **your saved service records**.
- *"I just got an oil change for $75."* → it offers to save it, and saves only **after you click Confirm**.
- *"Are there any recalls on my car?"* → it checks the **US government recall database (NHTSA)**.
- It remembers your **preferences** (like "keep answers short") between conversations.

It runs on **Amazon Web Services (AWS)**, mainly **Amazon Bedrock AgentCore**, and everything is built with **Terraform** (infrastructure as code).

> **Status:** this is a hands-on learning project, built one phase at a time. Phases 0–8 are done, including a measured evaluation ([report](docs/evaluation-report.md)); Phase 9 (final write-up) is next. See [progress](docs/progress.md).

---

## Table of contents
1. [How it works (the simple version)](#1-how-it-works-the-simple-version)
2. [The rules it follows](#2-the-rules-it-follows)
3. [Words you'll see](#3-words-youll-see)
4. [The phases: what each one built](#4-the-phases-what-each-one-built)
5. [Set it up yourself, step by step](#5-set-it-up-yourself-step-by-step)
6. [Cost and cleanup](#6-cost-and-cleanup)
7. [Project layout](#7-project-layout)
8. [Learn more](#8-learn-more)
9. [Next steps](#9-next-steps)

---

## 1. How it works (the simple version)

Think of it as a **smart service advisor** with four helpers:

| Helper | What it knows | AWS service |
|---|---|---|
| 📖 **The librarian** | What the owner's manual says, and on which page | Bedrock Knowledge Base + S3 Vectors |
| 🗂️ **The filing cabinet** | *Your* cars, mileage, service history and costs | DynamoDB |
| 🚨 **The recall checker** | Published safety recalls for your make, model and year | NHTSA public API, called by Lambda |
| 🧠 **The notebook** | Your preferences, and what you talked about before | AgentCore Memory |

The **advisor** (an AI model) reads your question, decides which helpers to ask, and writes the answer from what they return.

```mermaid
flowchart LR
  U["🧑 You"] --> A["🤖 AI advisor<br/>(AgentCore Runtime)"]
  A -->|"what does the manual say?"| KB["📖 Manuals<br/>(Knowledge Base)"]
  A -->|"tools"| GW["🚪 Tool front door<br/>(AgentCore Gateway)"]
  GW --> DB["🗂️ Your records<br/>(DynamoDB)"]
  GW --> R["🚨 Recalls<br/>(NHTSA)"]
  A <-->|"preferences"| M["🧠 Memory"]
  U -->|"clicks Confirm"| X["✅ Saver<br/>(only you can trigger it)"]
  X --> DB
```

## 2. The rules it follows

These are built into the code, not just requested of the AI:

1. **No made-up facts.** Manual answers must cite a page. If the manual doesn't say, the assistant says so.
2. **Your records come from the database, never from the AI's memory.**
3. **Math is done by regular code.** Totals and "due at" calculations are computed in Python, not by the AI. The code even checks the AI's answer for numbers that didn't come from a tool, and makes it rewrite them.
4. **Nothing is saved without your click.** The AI can only *propose* a change. A separate program the AI can't reach saves it after you confirm.
5. **You only see your own data.** Your user ID comes from the app, not from what you type. Typing "I'm someone else" doesn't work.
6. **Recalls are listed for a model, not confirmed for your car.** The assistant always tells you to check your 17-character VIN at [nhtsa.gov/recalls](https://www.nhtsa.gov/recalls).
7. **Safety first.** For brakes, steering, overheating or warning lights, it points you to the manual and a qualified mechanic.

## 3. Words you'll see

| Word | Plain meaning |
|---|---|
| **AI agent** | An AI that can *use tools* (look things up, calculate, propose actions), not just chat |
| **RAG** | "Retrieval-Augmented Generation": find the right document pages first, then have the AI answer *from those pages* |
| **Embedding / vector** | A list of numbers that captures what a piece of text *means*, so similar meanings can be found even with different words |
| **Chunk** | A small piece of a manual (about 200 words' worth) that gets its own vector |
| **MCP** | Model Context Protocol: a standard way for AI agents to discover and call tools |
| **Terraform** | A tool that builds cloud resources from text files, so the setup is repeatable |
| **Lambda** | A small piece of code AWS runs on demand, with no server to manage |
| **IAM role** | A permission badge for a program: it can do *only* what the badge allows |

## 4. The phases: what each one built

| Phase | What it built | Why it matters | Status |
|---|---|---|---|
| **0. Plan** | Architecture, decisions and costs, written down before any code | Big choices are recorded with reasons ([decisions](docs/decisions/)) | ✅ |
| **1. Foundations** | Terraform remote state, budget alert, storage bucket, database tables, image registry, logs and permissions | A safe, repeatable base, with a spending alarm first | ✅ |
| **2. Manual search (RAG)** | Downloaded the manuals, split them into chunks, compared chunk sizes, built the Knowledge Base on S3 Vectors | The assistant can find the right manual page and cite it | ✅ |
| **3. The agent** | An AI agent (Strands Agents) hosted on AgentCore Runtime, which searches the manuals for your car only | Questions get grounded, cited answers | ✅ |
| **4. Your records** | Tools to read history, total costs, see what's due, and propose changes, plus the confirm-before-save flow | The assistant works with *your* data, safely | ✅ |
| **5. Tools via Gateway** | Tools moved into Lambda functions behind AgentCore Gateway (MCP); NHTSA recalls added | Each tool has its own narrow permissions; any agent could reuse them | ✅ |
| **6. Memory** | AgentCore Memory for conversation history and preferences, kept separate per user | It remembers "keep answers short", but never caches your mileage | ✅ |
| **7. Web app** | A simple Streamlit page: pick a vehicle, chat, and Confirm/Cancel buttons (runs on your computer only) | A real interface instead of scripts | ✅ |
| **8. Measure it** | Tracing, a dashboard and alarms, and a 52-question test suite run against 3 setups | Proves how well it works, with numbers: [evaluation report](docs/evaluation-report.md) | ✅ |
| **9. Wrap-up** | Final docs, cost report, cleanup guide, blog post | Others can learn from it | ⏳ |

Each phase has a detailed write-up in [`docs/architecture/`](docs/architecture/) and concept notes with quiz questions in [`docs/learning-notes/`](docs/learning-notes/).

## 5. Set it up yourself, step by step

> Prefer to click through the AWS Console and learn each service? Use the **[Manual setup guide](docs/manual-setup-guide.md)**. The steps below use Terraform and `make`, which is faster and repeatable.

### What you need
- An **AWS account** you can create resources in. **This costs money**; see [Cost](#6-cost-and-cleanup).
- **AWS CLI v2**, logged in (`aws sts get-caller-identity` should show your account)
- **Terraform 1.10+**, **Docker** with `buildx`, **Python 3.13**, and **[uv](https://docs.astral.sh/uv/)**
- A Linux or macOS shell with `make`

### Step 1: Get the code and install Python packages
```bash
git clone <this-repo-url> && cd ai-vehicle-maintenance-assistant
uv venv --python 3.13 .venv
uv pip install -r requirements-dev.txt
make test          # runs the unit tests; no AWS needed
```

### Step 2: Turn on the AI models
In the AWS Console, open **Amazon Bedrock → Model catalog** (region **us-east-1**). Enable **Titan Text Embeddings V2** and **Nova 2 Lite**. Details: [manual guide §0](docs/manual-setup-guide.md#0-bedrock-model-access).

### Step 3: Create the Terraform state bucket (one time)
```bash
make bootstrap-plan        # shows what will be created; read it
make bootstrap-apply       # creates the bucket
make bootstrap-backend     # writes infrastructure/environments/dev/backend.hcl
```

### Step 4: Fill in your settings
```bash
cp infrastructure/environments/dev/terraform.tfvars.example infrastructure/environments/dev/terraform.tfvars
```
Edit it: set your **account ID**, your **email** for budget alerts, and your name as `owner`. Leave `agent_image_tag = ""` for now. This file is gitignored, so it never gets committed.

### Step 5: Build the tool package, then create the AWS resources
```bash
make lambda-build          # packages the Lambda tools into dist/lambda-tools.zip
make dev-init
make dev-plan              # ALWAYS read the plan before applying
make dev-apply
```
This creates the database, buckets, Knowledge Base, Lambdas, Gateway, Memory and permissions. The agent itself comes in step 7.

### Step 6: Add the manuals and sample data
The manuals are copyrighted, so they aren't in this repo.
1. Download the PDFs listed in `data/metadata/manuals-manifest.yaml`.
2. Put them in `data/manuals/<vehicle>/`, for example `data/manuals/toyota-camry-2020/`.
3. Then run:
```bash
make kb-sync-dry-run       # shows what will be uploaded
make kb-sync               # uploads and indexes the manuals (a few minutes)
make seed-dev              # adds test users: Alice (2020 Camry) and Bob (2020 Civic)
```

### Step 7: Build the agent and deploy it
```bash
make agent-push            # builds the agent container and prints AGENT_IMAGE_TAG=...
```
Put that tag into `terraform.tfvars` as `agent_image_tag`, then run:
```bash
make dev-plan && make dev-apply
```

### Step 8: Talk to it
**In your browser (easiest):**
```bash
make ui                    # then open http://127.0.0.1:8501
```
Pick a user and a vehicle in the sidebar and start chatting. If the assistant proposes a change, nothing is saved until you press **Confirm**. The app only runs on your own computer.

**From the command line:**
```bash
make agent-invoke VEHICLE=veh-alice-camry PROMPT="How much oil does my car take?"
make hosted-scenarios      # runs 8 example conversations end to end
make memory-scenarios      # checks that memory works and stays separate per user
make eval                  # the full 52-question evaluation, 3 setups (under $1, about an hour)
```
Want to try it without deploying the agent? `make agent-local VEHICLE=veh-alice-camry` runs it on your machine; it still uses AWS for the models and data.

### If something goes wrong
- **Claude models say "access denied":** see [this note](docs/troubleshooting/bedrock-claude-access-denied.md). The project uses Nova 2 Lite until Claude access works.
- **Big uploads time out behind a VPN (like Cloudflare WARP):** see [this note](docs/troubleshooting/cloudflare-warp-large-uploads.md).
- More fixes are in each phase's write-up under "Troubleshooting".

## 6. Cost and cleanup

- A **$25/month budget alert** is created in Phase 1, so you get an email early.
- Nothing runs a server 24/7. Most cost comes from **AI model calls while you test**, about $0.004 per question on Nova 2 Lite ([evaluation report](docs/evaluation-report.md)). Storage is cents per month.
- **Monitoring costs about $3.30/month while it exists** (9 custom metrics + 3 alarms, at AWS list prices). It's the main fixed cost, so destroy the stack when you're not using it.
- Every `make` target that costs money says **[BILLABLE]** in `make help`.

**Delete everything when you're done:**
```bash
make dev-destroy-plan      # read what will be deleted
make dev-destroy
```
The state bucket from step 3 is separate. Remove it last with `terraform -chdir=infrastructure/bootstrap destroy`.

## 7. Project layout

```
application/      The Python code
  agent/            the AI agent, its instructions, and safety checks
  tools/            tool definitions and the Lambda handlers
  services/         plain code: database access, cost math, schedules, NHTSA client
  rag/              manual processing and search
  frontend/         the Streamlit web app (app.py = screen, backend.py = sign-in + AWS calls)
infrastructure/   Terraform
  modules/          one folder per AWS service (s3, dynamodb, lambda, agentcore-*, ...)
  environments/dev/ wires the modules together for the dev environment
data/             manual list, metadata, maintenance schedules (no copyrighted PDFs)
scripts/          build, deploy, sync and test scripts (used by the Makefile)
tests/            unit tests (no AWS needed) and evaluation questions
docs/             architecture, decisions, learning notes, troubleshooting
```

## 8. Learn more

| If you want to... | Read |
|---|---|
| Understand each AWS service and build it by hand | [Manual setup guide](docs/manual-setup-guide.md) |
| See what's done and what's next | [Progress](docs/progress.md) |
| Understand why things were built this way | [Decisions (ADRs)](docs/decisions/) |
| Go deep on one phase | [Architecture write-ups](docs/architecture/) |
| Learn the AI concepts and test yourself | [Learning notes](docs/learning-notes/) |
| Work on the code with an AI assistant | [`CLAUDE.md`](CLAUDE.md), the project rules |

## 9. Next steps

### A. Learn what was built (recommended order)
Take one phase at a time. For each: read the write-up, then the concept notes, answer the **knowledge-check questions** at the end without looking, then open the code it points to.

| # | Topic | Read | Then try |
|---|---|---|---|
| 1 | The big picture and the rules | Sections 1–4 above, [Phase 0 architecture](docs/architecture/phase-0-architecture.md) | Explain the "four helpers" diagram out loud in 2 minutes |
| 2 | Infrastructure as code | [Phase 1](docs/architecture/phase-1-infrastructure.md), [manual setup guide](docs/manual-setup-guide.md) | `make dev-plan` and read every line of the plan |
| 3 | RAG: chunks, embeddings, search | [Phase 2](docs/architecture/phase-2-rag.md), [notes](docs/learning-notes/phase-2-concepts.md) | `make rag-dry-run`, then ask a manual question with `make agent-local` |
| 4 | The agent and its tools | [Phase 3](docs/architecture/phase-3-agent.md), [Phase 4](docs/architecture/phase-4-dynamodb.md) | Read `application/agent/prompts.py` and find each rule in the tests |
| 5 | Gateway and MCP | [Phase 5](docs/architecture/phase-5-gateway-mcp.md) | `make gateway-smoke` and follow one tool call end to end |
| 6 | Memory | [Phase 6](docs/architecture/phase-6-memory.md) | `make memory-scenarios`; explain why mileage is never stored in memory |
| 7 | The app and its trust boundary | [Phase 7](docs/architecture/phase-7-streamlit.md), [ADR-0018](docs/decisions/0018-local-ui-trust-boundary.md) | `make ui`, log a service, and press Confirm |
| 8 | Measuring quality | [Phase 8](docs/architecture/phase-8-observability-evaluation.md), [evaluation report](docs/evaluation-report.md) | Open the CloudWatch dashboard; pick 3 failures in the report and explain each |
| 9 | Why it's built this way | [Decisions (ADRs)](docs/decisions/) | For 5 ADRs, argue the rejected alternative, then say why it lost |

**Tip:** the best test of understanding is changing something small and predicting the result first. Examples: lower `KB_MAX_DISTANCE`, remove a prompt rule, or turn the checks off with `AGENT_DETERMINISTIC_CHECKS=off`. Then run `make test` or a few eval cases and see if you were right.

### B. Remaining work
| Next step | Why | Effort |
|---|---|---|
| **Phase 9: final write-up**: cost report, cleanup guide, blog post | Finishes the project for a portfolio | Docs only |
| **GitHub Actions pipeline**: lint, tests, Terraform validate, security and secret scans on every push; optional read-only `terraform plan` on pull requests (OIDC, no stored keys) | Proves on every change that everything still passes | Small; free on a public repo |
| **Threat model** (one page): what an attacker could try, and which layer stops it | Shows the security thinking in one place | Docs only |
| **Fix the open issue**: safety answers don't always search the manual ([report §6](docs/evaluation-report.md)) | The last known grounding gap | Small code change + eval |
| **Prompt caching** | Input tokens are about 80% of model cost, and most of them are the same system prompt and tool list resent on every call, so this is the biggest cost saving | Small |
| **Claude models** once account access works ([troubleshooting](docs/troubleshooting/bedrock-claude-access-denied.md)) | The originally planned model (ADR-0008); compare it with `make eval` | Config change + eval |
| **Real sign-in** (Amazon Cognito) instead of the dev user picker | Needed before anyone else could use the app | Medium |
| **More evaluation**: repeat runs per case, a poisoned-document test, cases from real conversations | Tighter numbers and fewer blind spots | Medium |

### C. Before you step away
- **Confirm the AWS alert email** (an SNS subscription link), or the alarms can't reach you.
- **Not using it for a while?** `make dev-destroy-plan` then `make dev-destroy` stops all ongoing cost. Everything can be rebuilt from this repo with the steps in section 5.

**Built with:** Amazon Bedrock AgentCore (Runtime, Gateway, Memory, Observability) · Bedrock Knowledge Bases · Amazon S3 Vectors · DynamoDB · Lambda · ECR · IAM · CloudWatch · AWS Budgets · NHTSA API · Python · Strands Agents · MCP · Streamlit · Docker · Terraform · pytest
