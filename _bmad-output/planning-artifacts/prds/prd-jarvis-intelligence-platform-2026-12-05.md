# JARVIS – PRODUCT REQUIREMENTS DOCUMENT
## Intelligence Platform & Autonomous AI Company Upgrade

**Received from the owner:** 2026-12-05
**Document version:** 2.0
**Document type:** Existing application upgrade
**Priority:** Critical

> Note: the assistant's display name is configuration (`AOS_AGENT_NAME`). "JARVIS" below is the owner's
> working name for the product; never write it into source, UI or prompts.

## Owner's build order (2026-12-05)

1. **Priority 1 – Intelligence foundation (start here):** provider-independent AI gateway, context manager, memory retrieval, tool execution and response verification.
2. **Priority 2 – Quality measurement:** a test suite comparing current JARVIS against the upgraded version, so we know whether it actually became smarter.
3. **Priority 3 – Employee orchestration:** all existing employees use the same intelligence platform with different roles, tools and permissions.
4. **Priority 4 – Business and creative execution:** website intelligence, marketing, social publishing and realistic UGC generation.
5. **Priority 5 – UI and operational controls:** cinematic interface, connected logs, provider controls and global ON/OFF.

---

# 1. Executive Summary

Upgrade the existing JARVIS application into a powerful AI intelligence and execution platform.

JARVIS must be capable of understanding complex instructions, analysing information, reasoning through problems, using tools, delegating tasks, remembering relevant context, verifying results and communicating meaningful conclusions. It must not behave like a basic chatbot that simply forwards messages to an LLM.

The system must have its own intelligence orchestration layer, independent of any particular AI model or provider. NVIDIA remains an available provider, but the architecture must support adding, removing, configuring and switching AI providers and models without changing the business logic of JARVIS or its employees.

The system must support: high-quality conversational responses; complex reasoning and analysis; reliable tool execution; context-aware conversations; persistent and searchable memory; multi-step task execution; AI employee collaboration; model and provider selection; automatic model routing; model fallback and recovery; response quality evaluation; cost and performance management; business and website intelligence; realistic UGC generation; social-media management; connected activity logs; owner-controlled automation.

**Core principle: JARVIS must own the intelligence workflow, while AI providers supply the models used within that workflow.**

---

# 2. Blunt Assessment of the Current System

The existing JARVIS already has useful infrastructure: Python backend, React frontend, SQLite database, Telegram, five AI workers, a persistent queue and 43 tools. The objective is to improve this infrastructure, not discard it.

| Existing concern | Why it matters | Required improvement |
|---|---|---|
| Fixed model assignments | One slow or unsuitable model can affect an entire employee | Dynamic model selection |
| Multiple model fallbacks | Fallback may not preserve task context or output quality | Controlled fallback and validation |
| Long-running requests | Agents become slow or time out | Timeouts, asynchronous jobs and routing |
| No proper model cost ledger | Zero recorded cost may be mistaken for free usage | Actual provider usage and cost tracking |
| Limited media input | Agents cannot properly analyse all supplied images | Shared multimodal input interface |
| Weak response verification | An answer can sound confident but be wrong | Evidence and verification workflow |
| Unstructured memory | Relevant previous work may not be retrieved | Searchable, governed memory |
| Duplicate Telegram messages | One instruction can cause repeated processing | Idempotent event processing |
| Template-based videos | Slideshow output is not realistic UGC | Genuine hosted video-generation pipeline |
| Tight provider coupling | Changing a model may require code changes | Provider-independent AI gateway |

## 2.1 What must not happen

- Do not solve every issue by adding more AI models.
- Do not assign the most expensive model to every request.
- Do not use one model for every kind of task.
- Do not assume a successful API response means a correct answer.
- Do not allow employees to invent facts to complete a task.
- Do not allow an agent to claim that it executed a tool when it did not.
- Do not lose context when changing models.
- Do not allow an unavailable provider to stop the entire application.
- Do not rewrite the application without inspecting existing dependencies.

---

# 3. Product Vision

The Owner should be able to say: "Analyse GHUMR, identify the five biggest opportunities to increase sales, review the product catalogue, check the website experience and create a practical marketing plan."

JARVIS should understand the complete request, break it into tasks, retrieve relevant information, select appropriate models, assign work to employees, use approved tools, verify findings and present a consolidated report. It should distinguish verified facts, model-generated interpretations, assumptions, recommendations and unknown information, and explain what it has actually completed and what still requires approval.

Correctness, useful results and reliability come before conversational fluency.

---

# 4. Existing System Baseline

| Component | Existing system |
|---|---|
| Backend | Python |
| Frontend | React |
| Application | http://127.0.0.1:8420 |
| Database | SQLite, `data/live/aos.db` |
| Communication | Telegram |
| AI integration | NVIDIA-hosted APIs |
| Task execution | Persistent database-backed queue |
| Existing tools | 43 tools |
| AI workforce | Five existing employees |
| Startup | Automatic at user login |

## 4.1 Existing employees

| Employee | Role | Main responsibility |
|---|---|---|
| (Assistant) | CEO / AI Manager | Reasoning, orchestration and coordination |
| Dev Malhotra | CTO | Development and technical intelligence |
| Ananya Iyer | QA Manager | Validation and quality assurance |
| Meera Kapoor | Marketing Manager | Marketing and content strategy |
| Zoya Mirza | UGC Creator | Video, images and creative production |

Do not add permanent employees without approval.

## 4.2 Existing features to preserve

Daily reminders and personal routines; Telegram commands and task creation; persistent task queue; memory and decision journal; money tracking; personal goals; What Should I Do Now; missed activity summaries; existing approvals; existing tools and permissions; existing business integrations; existing UI pages; existing employee identities and histories.

---

# 5. Core Architecture – Intelligence First

The system must separate intelligence orchestration from model-provider integrations.

```text
OWNER
  -> UI (central chat, direct employee chat, global ON/OFF, approval centre)
  -> INTELLIGENCE ENGINE
       intent understanding, context manager, memory retrieval, task planner,
       model router, reasoning & execution controller, tool orchestrator,
       response verification, response composer
  -> PROVIDER-INDEPENDENT AI GATEWAY
       provider registry, model registry, capability registry, provider adapters,
       fallback controller, usage & cost tracking
       -> NVIDIA, OpenAI, Anthropic, Google, xAI, other compatible providers
  -> TOOLS / MEMORY / DATABASE / EMPLOYEES / BUSINESS MODULES
```

The provider list represents supported integration targets, not a claim that each is configured.

Every AI-powered module calls the central intelligence layer rather than a provider API. Employees request a capability from the gateway; the gateway decides which configured provider and model can perform it. Changing a model must not require rewriting employee workflows.

---

# 6. Multi-Provider & Multi-Model Management (Critical)

## 6.1 Provider management
Each provider: name, type, API endpoint, authentication method, credential reference, connection status, enabled state, available models, supported capabilities, request limits, usage, configuration validation. OpenAI-compatible APIs use a compatible adapter; others get a dedicated adapter. Do not assume identical request formats, tool calling or multimodal support.

## 6.2 Model registry
Each model: internal ID, provider, display name, API model ID, type (chat, reasoning, image, video, audio, embedding), capabilities, verified context limit, input price, output price, measured latency profile, status (available, unavailable, disabled, unverified), default flag, version. Verify capabilities and pricing from documentation or integration tests, never from the name.

## 6.3 Capabilities
General conversation, complex reasoning, coding, structured output, function/tool calling, web research, image understanding, video understanding, image generation, video generation, speech recognition, speech generation, embeddings, long-context processing. A model is selected only for tasks it supports.

## 6.4 Model selection controls
The Owner can: set a global default; set a default per employee; set a model per task category; switch model mid-conversation; temporarily override; disable a provider; disable a model; configure fallbacks; restore previous configurations; test a model before production use. Available in the AI Control Center and from chat settings.

## 6.5 Example configuration
Rows for: CEO complex reasoning, CEO quick chat, Dev coding, Ananya QA, Meera marketing, Zoya creative planning, image analysis, video generation — each with a configurable primary and fallback.

## 6.6 Provider switching
Switching must not delete history or memory, reset identity, lose task state or tool permissions, change workspace configuration or interrupt unrelated tasks. An active conversation keeps its ID and context; the new model gets the context, system instructions, relevant memory and tool definitions, translated by the gateway.

## 6.7 Model fallback
On failure: identify the failure type; decide whether a retry is appropriate; find another model supporting the same task; preserve context; validate the fallback response; record the change; tell the Owner when quality, cost or capability is materially affected. No infinite retries; no silent downgrade of a complex task to a weak model; if no suitable model, report the task as blocked.

## 6.8 Provider health
Track availability, auth failures, rate limits, latency, timeout frequency, failed requests, usage, cost, model-specific errors. Avoid unhealthy providers with configurable circuit breakers.

---

# 7. Response Quality & Intelligence Engine (Highest priority)

## 7.1 Request understanding
For each request: intent, expected output, complexity, workspace, employee, required context, required tools, risk level, whether clarification or approval is needed. Simple messages take a light path; complex tasks get deeper planning.

## 7.2 Complexity levels
1. Simple — greetings, short questions, basic explanations, simple calculations, small text changes.
2. Contextual — previous conversations, workspace info, existing tasks, brand or project info.
3. Analytical — comparisons, research, business analysis, technical investigations, recommendations.
4. Multi-step execution — website projects, campaigns, complex development, multi-employee work, long media generation.

## 7.3 Context management
Retrieve the current conversation, relevant previous conversations, workspace details, employee role, previous decisions, task history, approved documentation, files, business info and tool results. Send only what is relevant, prioritised within the selected model's real context limit.

## 7.4 Memory retrieval
Categories: owner preferences, personal assistant info, business info, workspace memory, brand guidelines, product info, technical knowledge, decisions, task history, employee knowledge, successful workflows, failed workflows. Retrieval weighs relevance, recency, workspace and permissions; GHUMR memory must not influence a Railzy task.

## 7.5 Reasoning and planning
Understand the objective, identify missing information, break into subtasks, find dependencies, select models, assign employees, execute authorised actions, check intermediate results, verify deliverables, compose one response. Do not expose private reasoning traces; give explanations, decisions, evidence and summaries.

## 7.6 Tool execution
For every call: validate availability, permissions and arguments; execute; capture the actual result; handle errors; record; verify important outcomes. "I have updated the website" is not proof — check the real website or API result before reporting success.

## 7.7 Response verification
Before important responses check: does it answer the request; is it supported by evidence; are assumptions marked; are important facts missing; were tools actually executed; do results support the conclusion; does it conflict with known information; does it respect permissions; is it complete. For high-impact tasks use an independent check where justified: deterministic, database, API response, automated tests, independent model review, source comparison. Agreement from a second model is not proof.

## 7.8 Response composition
Direct, accurate, relevant, context-aware, structured, actionable, appropriately detailed, honest about uncertainty, clear about done versus pending. Avoid generic answers, restating the request, padding, fake progress, unsupported confidence, unproven success, invented information.

## 7.9 Clarification and uncertainty
Ask only when a missing detail materially changes the result. Label information as confirmed, estimated, assumed or unknown. Never fabricate a source, tool result or completed action.

---

# 8. Quality Evaluation & Continuous Improvement

## 8.1 Evaluation dataset
Representative tasks: simple chat, complex reasoning, technical questions, coding, business analysis, marketing planning, workspace questions, memory retrieval, tool execution, multi-employee delegation, image understanding, UGC planning, error recovery, provider switching. Approved historical examples, sensitive data protected.

## 8.2 Metrics
Answer relevance, factual correctness, context accuracy, tool success, task completion, instruction adherence, hallucination incidents, latency, cost, owner correction rate. Not only model grading: deterministic checks and human-reviewed examples too.

## 8.3 Benchmarking
Compare configured models on the same tasks: quality, accuracy, latency, cost, tool-calling reliability, context handling, capability compatibility. Never choose from marketing claims alone.

## 8.4 Learning from feedback
Corrections, rejections, approvals, added context and "poor" marks are stored with context and workspace and used to improve. Production prompts, tools, permissions and model settings never change automatically without approval.

---

# 9. Agent and Employee Intelligence

## 9.1 Employee configuration
Identity, role, responsibilities, system instructions, allowed tools, permissions, workspace access, memory scope, default model, fallback models, supported task types, output requirements, QA requirements.

## 9.2 CEO
Understands complex instructions, plans, delegates, monitors progress, resolves dependencies, consolidates reports, verifies outcomes, manages approvals, keeps organisational context.

## 9.3 Dev Malhotra – CTO
Analyses codebases, diagnoses issues, recommends website improvements, analyses product placement and categorisation, reviews performance and SEO, implements approved changes, provides evidence, coordinates with QA.

## 9.4 Ananya Iyer – QA Manager
Validates important deliverables, tests code and integrations, validates media, checks completion evidence, finds regressions, returns failed work, writes test reports. Independent of what she reviews.

## 9.5 Meera Kapoor – Marketing Manager
Workspace-specific strategy, research, campaigns, content briefs, audience performance, coordinates with Zoya, measurable recommendations.

## 9.6 Zoya Mirza – UGC Creator
Realistic UGC videos, reusable and campaign-specific AI models, product images, reels and social assets, faithful product characteristics, supports real creator footage, submits output for QA.

## 9.7 Communication
The Owner can talk to any employee directly. The CEO coordinates through structured internal messages, which do not flood the Owner's chat or Telegram.

---

# 10. Business Workspaces

1. **GHUMR** — https://ghumr.in. Indian heritage-inspired ethnic fashion, "Wear Your Journey". Sarees, half-sarees, kurtis, lehengas, ethnic sets, Anarkali suits, gowns, kurta sets, co-ords, dupattas, blouses, dress materials. Collections: Varanasi, Madhya Pradesh, Rajasthan, Lucknow, Kutch. Preserve the official logo exactly.
2. **GHUMR Bazaar** — https://bazaar.ghumr.in. Separate identity, catalogue, strategy, social accounts and analytics.
3. **Railzy** — https://railzy.in. Inspect the real business before recommending; assume nothing.
4. **Explore The Unmapped** — creator workspace: YouTube @ExploreTheUnmapped, Instagram explore_the_unmapped, Facebook profile 100088301251160. Personal content stays separate from business marketing.

Every task, memory, file, social account, approval and campaign has an explicit workspace. Prevent cross-workspace publishing and leakage.

---

# 11. Website Intelligence

Homepage, navigation, listings, product details, mobile, performance, SEO, categorisation, search, conversion journey, image quality, technical errors. The CTO recommends homepage placements, featured products and collections, category and product-page improvements, technical fixes and SEO opportunities, each with evidence, expected benefit, risk and effort. Production changes need Owner approval.

---

# 12. UGC Studio & Media Intelligence (Critical)

The owner's uploaded fashion Reel is the quality reference: a realistic human-model product reel, not a slideshow.

Capabilities: realistic adult AI models, reusable brand models, campaign models, product reference images, image-to-video, human movement, full-body shots, close-ups, fabric details, natural environments, text overlays, CTA, 9:16 export.

Preserve colour, fabric, print, pattern, neckline, sleeves, length, embroidery and construction.

Generation uses replaceable hosted providers that declare their capabilities. NVIDIA is a target, not a hardcoded dependency. Never pick a text-only model for video.

Proof-of-concept gate before full build: product image understanding, reference-conditioned model generation, realistic movement, design consistency, multiple scenes, final assembly, visual QA. If a provider cannot reach the quality, report it. Never label FFmpeg slideshows as realistic AI UGC.

---

# 13. Marketing & Social Media

Meera runs separate strategies per workspace: plans, calendars, campaigns, captions, titles, hashtags, promotion, reel scripts, CTAs, platform adaptations. Accounts connect through official APIs and OAuth (Instagram professional, Facebook Pages, YouTube).

## 13.1 Individual approval
Every post or video needs explicit Owner approval tied to the exact media version, caption, hashtags, platform, destination account and scheduled time. A changed version needs new approval. Clear Approve/Decline buttons. No blanket campaign approval.

## 13.2 Audience analytics
Followers, subscribers, views, reach, impressions, engagement, likes, comments, shares, saves, watch time, CTR — turned into growth recommendations.

---

# 14. Central Activity Logs

Log owner commands, CEO decisions and delegation, employee actions, tool runs, website and code changes, QA results, marketing, UGC generation, publishing, approvals, model requests, provider failures, tokens and cost, queue operations, system health.

Lifecycle: Owner Command → Task → Employee → Model → Tool Execution → Result → QA → Approval → Final Outcome.

Each event: ID, timestamp, workspace, task ID, parent event ID, actor, module, provider/model, operation, status, duration, result summary, error. Searchable and filterable by employee, workspace, module, task, provider, status. Secrets redacted. Survives restarts.

---

# 15. Global ON/OFF Control

Header control with ON, PAUSING (no new autonomous work; checkpoint active work) and OFF (no autonomous execution, scheduled jobs, employee processing or new AI requests). OFF preserves data, memory, history and logs, keeps the dashboard and manual administration available, and blocks autonomous outgoing messages. Turning ON checks the queue, recovers safe pending work, validates integrations, restores workers and reports missed and failed activity. Never cut a database transaction mid-way.

---

# 16. Telegram Reliability

Fix duplicate processing: update-ID idempotency, processing records, duplicate prevention, safe retry, error logging, correct polling configuration. One update never creates multiple tasks or replies. Internal employee discussion never goes to the Owner.

---

# 17. Memory & Knowledge

Persistent, searchable, workspace- and employee-scoped memory; decision history; knowledge sources; file references; feedback history; provenance. Distinguish an Owner instruction from a model assumption. Memory never overrides a newer explicit instruction. Controlled correction and review.

---

# 18. Voice and Future Hardware

Interfaces for microphone, speaker, ASR, TTS, camera and vision, inactive until configured and approved. No continuous mic or camera access by default. Reuse existing speech integrations.

---

# 19. UI & UX

Keep the React app and improve its pages (Command Center, 3D Virtual Office, Team, Tasks, Approvals, AI Control Center, Studio, Creator, Social, Reports, Calendar, Alarms, Projects, Workspaces, Dev, Notifications, Settings).

- **Command Center:** status, active tasks, employee status, pending approvals, alerts, recent activity, provider health, queue.
- **Chat:** main and direct employee chat, model and provider selector, task progress, tool summaries, attachments, approval actions, searchable history.
- **AI Control Center:** providers, model registry, selection, employee assignments, task routing rules, fallbacks, health, benchmarking, cost, usage, evaluation results.
- **Visual design:** the owner's JARVIS Reel as direction — dark, deep blue and charcoal, controlled blue/orange accents, professional type, subtle animation, functional virtual office. No excessive animation or 3D.

---

# 20. Performance & Infrastructure

Windows 10, 16 GB RAM, AMD GPU, under 50 GB free disk; no usable local GPU for AI.

Mandatory: no local AI models, no Ollama, no ComfyUI, no local video models, no heavy background infrastructure without justification, no unnecessary workers. Hosted AI only. Modules run only when needed; video never blocks chat; website analysis on demand or schedule; voice and camera off until enabled. Monitor CPU, RAM, disk, queue, workers, modules and provider requests.

---

# 21. Database & Migration

Protect the SQLite database. Before changes: inspect the full schema, map dependencies, make and verify backups, find redundant tables and duplicates, design migrations, test on a copy, validate history, provide rollback. Migrations only; no deletion without evidence.

---

# 22. Security & Permissions

Keep granular permissions: role-based and tool-level access, workspace isolation, credential and OAuth token security, audit logs, approval enforcement, restricted shell and production operations, secret redaction. Keys never in frontend code or prompts, never logged in full.

---

# 23. Implementation Roadmap

- **Phase 0 – System audit** (no destructive changes): architecture diagram, capability inventory, technical debt, dependency map, migration plan, provider assessment, gap analysis against this PRD.
- **Phase 1 – AI gateway & provider independence.** Exit: switch between two independently configured providers without rewriting employee code or losing conversation context.
- **Phase 2 – Intelligence engine** (intent, context, memory, planning, routing, tool orchestration, verification, composition, recovery). Exit: representative complex tasks complete with evidence, correct context and honest reporting.
- **Phase 3 – Quality & evaluation.** Exit: measurable improvement against a recorded baseline.
- **Phase 4 – AI workforce.** Exit: all employees use the common platform.
- **Phase 5 – Business intelligence.** Exit: each workspace analysed independently.
- **Phase 6 – Marketing & social.** Exit: individually approved content published to the correct accounts.
- **Phase 7 – UGC studio.** Exit: output passes the agreed visual and product-accuracy benchmark.
- **Phase 8 – System control & UI.** Exit: the Owner controls and inspects the whole system from the UI.
- **Phase 9 – Production hardening:** regression, restart, outage, model switching, queue recovery, security, permission, isolation and performance testing.

---

# 24. Mandatory Acceptance Criteria

| ID | Criterion |
|---|---|
| J-01 | Existing application remains functional |
| J-02 | Existing useful database records are preserved |
| J-03 | Providers can be added without changing employee business logic |
| J-04 | Models can be added and configured dynamically |
| J-05 | Models can be switched globally and per employee |
| J-06 | Models can be selected by task capability |
| J-07 | Fallback preserves relevant context |
| J-08 | Provider failure does not crash the system |
| J-09 | Model costs and usage are tracked |
| J-10 | Complex tasks use structured planning |
| J-11 | Relevant memory is retrieved |
| J-12 | Tool execution results are verified |
| J-13 | Unsupported claims and fabricated execution results are rejected |
| J-14 | Important responses undergo quality checks |
| J-15 | Evaluation results can compare configured models |
| J-16 | Owner feedback can improve future performance |
| J-17 | Existing employees retain identities and permissions |
| J-18 | All workspaces remain isolated |
| J-19 | UGC uses verified hosted generation services |
| J-20 | Every social post requires individual approval |
| J-21 | Activity logs connect the complete task lifecycle |
| J-22 | Telegram messages are processed idempotently |
| J-23 | Header ON/OFF safely controls autonomous execution |
| J-24 | Inactive modules consume minimal resources |
| J-25 | Voice and camera remain inactive until enabled |

---

# 25. Mandatory Development Instructions

1. Audit before changing. 2. Do not rebuild from scratch. 3. Do not remove working capabilities without approval. 4. Do not delete records without analysis and backups. 5. No provider hardcoded in employee logic. 6. No model assignments hardcoded in workflows. 7. Do not assume provider compatibility. 8. Do not assume a capability without verification. 9. No expensive model for every simple request. 10. Do not downgrade important tasks without telling the Owner. 11. No success claims without execution evidence. 12. No fabricated facts or sources. 13. Do not bypass QA or approval. 14. No publishing without individual approval. 15. No local AI models. 16. No unnecessary background infrastructure. 17. No autonomous changes to production code or permissions. 18. No unnecessary internal notifications. 19. Never silently discard failed jobs. 20. Never trade data integrity for speed.

Every phase reports: summary, files changed, database changes, APIs changed, provider/model changes, tests run, evidence, known limitations, security implications, rollback instructions.

---

# 26. Definition of Success

Intelligence, accuracy, adaptability (NVIDIA today, any configured provider tomorrow), execution, organisation, memory, reliability, business intelligence across four workspaces, genuinely realistic hosted UGC, owner control (approve, decline, inspect, pause, switch off) and transparency (connected, inspectable history).

**The system should become an intelligent, provider-independent AI operating system for the Owner's personal and business operations — not a chatbot tied to one model provider.**
