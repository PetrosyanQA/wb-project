# Внешние заметки: ИИ-агенты для поиска товара (от пользователя, 2026-11-03)

Источник решений по досье (чертёж из жалоб, 10c, 14b, происхождение цифр, эталонные тесты). Ниже — текст как получен.

# External research notes — AI product research agents

## 1. Amazon Omniscient
URL: https://github.com/Umair706/amazon-omniscient
README says it is open-source Amazon FBA research software. Claims: Amazon search/product/review/BSR scraping; 1688 supplier scraping for prices/MOQ/ratings; listing quality across 7 dimensions; BSR sales estimation; landed costs; complaint-driven product blueprints; LLM review analysis; 52-week bull/base/bear projections; 0-100 score with hard filters; launch playbook. Architecture: FastAPI + Celery + Redis + PostgreSQL/TimescaleDB + Playwright + LLM. Important lesson: staged pipeline from collection → reviews/competitors → product blueprint → suppliers → landed cost → scoring → financial projections. README does not independently prove successful products sold; treat as implementation reference, not performance case study.

## 2. SamurAIGPT open-ai-ecommerce-agent
URL: https://github.com/SamurAIGPT/open-ai-ecommerce-agent
README describes review mining, marketplace intelligence, local leads, and cross-border research. It lists marketplace_search, product_detail, keyword_metrics and product_reviews, but notes Amazon review mining and other marketplace capabilities are Coming Soon/not live; live-data claims should not be assumed. Important lesson: clearly label capabilities as live/blueprint/coming soon and keep all actions read-only.

## 3. Anthropic commerce-agents
URL: https://github.com/anthropics/commerce-agents
Reference blueprint with shopping and merchant agents. Uses skills, tool contracts, gates, provenance/fencing, budgets, memory, backend interfaces and staged writes requiring human approval. Explicitly says companies/data are fictional and nothing places orders or changes live listings. Important lesson: separate orchestrator from backend, enforce ordered flows/gates in tools, stage changes, add evals/smoke tests, and do not interpret demo as production proof.

## 4. n8n Firecrawl e-commerce research workflow
URL: https://n8n.io/workflows/14405-research-e-commerce-products-with-firecrawl-and-ai-for-a-full-market-report/
Workflow: user gives product/budget/region; agent plans strategy; Firecrawl searches/scrapes marketplaces; LLM returns market overview, top products, pricing, ratings, reviews, complaints, recommendations and market gaps. Supports Amazon/Noon/Jumia/AliExpress/eBay with regional currencies. Important lesson: define market, budget, region first; use raw source pages; structured report. No verified sales case proof.

## 5. FlatNine/usecart ecommerce-skills
URL: https://github.com/FlatNineOrg/ecommerce-skills
Skills exposed via Cart MCP: product-research, niche-analysis, competitor-spy, pricing-intel, supplier-finder, trend-alert, store-audit. README examples return product/price/vendor/trend/opportunity assessment. Important lesson: skills should be thin orchestration over tools/MCP and separate commands by job; repo does not prove product sales outcomes.

## 6. Nexscope/OpenClaw article
URL: https://www.nexscope.ai/blog/openclaw-for-amazon-sellers-10-use-cases
Claims cross-platform product research from Amazon BSR, Google Trends, social mentions; review mining; complaint examples and opportunity gaps. It reports a test of 39,631 reviews in under 20 min and a pet-water-bottle example with leak/capacity complaints, but this is vendor-published marketing material, not an independently audited launch case. Important lesson: use complaint frequency + direct quotes + product spec, and validate external signals against marketplace demand.

## 7. User's Amazon-Skills
URL: https://github.com/PetrosyanQA/Amazon-Skills
README lists 53 skills for keyword research, product research, niche finding, sales estimation, competitor monitoring, reviews, FBA/tariffs, listing and PPC. README explicitly says skills alone cannot access live marketplace data. Important lesson for wb-project: do not add skills without data adapters/MCP and evidence gates.

## General conclusion
Public projects mostly document capabilities/architecture; credible independently verified "agent found product and it sold" evidence is rare. Use them as design references, not proof of ROI. Strong common pattern: collect raw data → normalize → review/complaint mining → supplier/MOQ/landed cost → scenario economics → hard gates → human-approved sample/test → post-launch actuals/learning.
