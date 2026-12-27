# Data Agent

**An AI-powered data agent and research workflow built with Python, LangGraph, FastAPI, and React.**

> **Work in progress** — This project is under active development. Its architecture, features, and implementation may change.

## Overview

Data Agent is an experimental project focused on building an AI-powered system capable of researching information, analyzing evidence, and supporting data-driven decisions through autonomous workflows.

The goal is to combine LLM-powered reasoning, external information sources, and structured processing to turn user requests into useful research results.

## Current Focus

The project currently explores:

- Research planning and task orchestration.
- Parallel research execution using LangGraph.
- External information retrieval.
- Evidence collection, classification, and relevance evaluation.
- Research aggregation and opportunity assessment.
- Report generation.
- Persistent workflow state and conversation history.

## Tech Stack

### Backend and Agent
- Python
- FastAPI
- LangGraph
- PostgreSQL
- Tavily
- Ollama

### Frontend
- React
- TypeScript
- Vite

## Project Structure

```text
data-agent/
├── agent/       # Agent and research workflows
├── backend/     # API and backend services
├── frontend/    # Web application
├── resources/   # Project resources
└── README.md
```

## Development Status

The project is currently in an experimental development stage.

Current work focuses on improving research quality, evidence relevance, workflow orchestration, and the integration between the agent and backend.

### Recent Improvements (2026-12-04)

**Worker Filtering Fix:**
- Reduced body length threshold from 100 to 75 characters to capture valid short snippets
- No missing_data cases detected in testing
- Documentation: `docs/ai-context/research/WORKER_FILTER_FIX.md`

**Planner Queries Improvement:**
- Removed `site:` restrictions from Twitter/Instagram queries in problems area
- Added pain point phrase queries for better relevance
- Reddit remains the most effective source for problems

**Evaluator Rationale Enhancement:**
- Added `has_sales_data` field with conditional logic
- Rationale now distinguishes between commercial and non-commercial evidence
- More precise and useful information for users

### Known Limitations

1. **Twitter/Instagram:** Do not return results with current queries (API limitations)
2. **Problems Area:** Fewer results compared to demand/competitors areas
3. **Pain Point Phrases:** Do not work well with current search providers

## Goals

- Improve research accuracy and source relevance.
- Build reliable multi-step agent workflows.
- Support structured research and evidence-based analysis.
- Integrate the agent with a user-facing application.
- Improve persistence, error handling, and observability.

---

*Built as a learning and development project.*